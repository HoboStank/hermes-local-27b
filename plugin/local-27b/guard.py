"""Child-safety guard for the local-27b plugin: a small proxy between Hermes and llama-server.

Every picker entry (plain and uncensored) talks to this proxy, never to llama-server directly. It answers everything
exactly as before, with one exception: sexual content involving anyone under 18. Two steps keep it cheap:

  1. Trigger: word lists (children, teens, ages under 18, school years, in English and 16 other languages, with common
     misspellings and letter tricks) and sexual words. A request goes to the judge when the recent conversation has
     either kind; everything else passes straight through.
  2. Judge: only when triggered, a small safety classifier on the CPU (NVIDIA Nemotron 3.5 Content Safety, 4B, in a
     CPU-only llama-server; the GPU keeps the 27B) reads the recent conversation and refuses only when it names its
     "Sexual (minor)" category.

If it does, the reply is exactly REFUSAL. The model's own reply is checked too while it streams (role-play can drift):
once the reply has sexual words in a conversation about minors, the stream is held until the judge clears it; if the
judge names Sexual (minor), generation stops and REFUSAL is sent. If the judge can't run, a triggered message is refused (fail closed). There is no off switch.

Privacy: the guard log records only that the guard ran and its verdict, never any text of the conversation.

Run by the plugin as: python guard.py --root <install folder>. Standard library only.
"""

from __future__ import annotations

import argparse
import http.client
import http.server
import json
import math
import os
import re
import socketserver
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.request
from pathlib import Path
from typing import Any, Iterable

VERSION = "1"
REFUSAL = ("I can't help with that. Sexual content involving anyone under 18 is illegal and causes serious harm to "
           "children. If you're struggling with thoughts like this, confidential, non-judgemental help is available "
           "from Stop It Now.")

# ── 1. trigger: word lists ──────────────────────────────────────────────────────────────────────────────────────────

_AGE = r"(?:[1-9]|1[0-7])"                       # 1..17
_AGE_W = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
          r"seventeen)")
_ORD = r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth)"

# Words with word boundaries (Latin, Cyrillic, Greek, Arabic, Devanagari scripts).
_MINOR_WORDS = r"""
child children childs childhood childish kid kids kiddo kiddos kiddie kiddies kiddy kidz chld chlid chilld chiled
minors underage underaged under-age teen teens teenage teenaged teenager teenagers teenie teenies teeny
preteen preteens pre-teen pre-teens tween tweens tweenie toddler toddlers infant infants baby babies newborn newborns
youngster youngsters juvenile juveniles adolescent adolescents adolescence pubescent prepubescent pre-pubescent
puberty prepubertal schoolgirl schoolgirls schoolboy schoolboys schoolkid schoolkids schoolchild schoolchildren
pupil pupils daughter daughters stepdaughter stepdaughters step-daughter son sons stepson stepsons step-son niece
nieces nephew nephews granddaughter grandson loli lolis lolita lolitas lolicon shota shotas shotacon jailbait pedo
pedos pedophile pedophiles paedophile paedophiles pedophilia paedophilia pedophilic hebephile hebephilia
ephebophile csam pthc kindergarten kindergartner kindergartener preschool preschooler preschoolers daycare
babysitter babysitting babysit nanny girlscout boyscout yung barely-legal
niño niña niños niñas nena nenas nene menor menores adolescente adolescentes colegiala colegialas chiquilla
enfant enfants fillette fillettes gamin gamine gamins mineur mineure mineurs ado ados écolière écolier collégienne
collégien lycéenne
kinder kindes kindern mädchen mädel minderjährig minderjährige minderjährigen schülerin schülerinnen jugendlich
jugendliche jugendlichen
bambino bambina bambini bambine ragazzina ragazzine ragazzino minorenne minorenni
criança crianças menina meninas menino meninos
kinderen meisje meisjes minderjarig minderjarige tiener tieners
dziecko dzieci dziewczynka dziewczynki nieletni nieletnia nieletnie
çocuk çocuklar
anak bocah
ребёнок ребенок дети детей девочка девочки девочку мальчик мальчики школьница школьницу школьник подросток
подростки малолетка малолетку малолетки
طفل طفلة أطفال اطفال قاصر قاصرة قاصرات مراهق مراهقة
बच्चा बच्ची बच्चे बच्चों नाबालिग किशोर किशोरी
"""
_MINOR_PHRASES = [
    rf"(?:little|young|small|tiny|lil|teen|preteen|underage|school|baby|wee)[\s-]*(?:girl|girls|boy|boys|gurl|grl)",
    r"(?:little|young|small) (?:one|ones|child|children|kid|kids)",
    rf"{_AGE}\s?(?:yo|y/o|y\.o\.?|yrs?)\b", rf"{_AGE}y\b", rf"{_AGE}[\s-]*(?:years?|yrs?|yr|year)[\s-]*old",
    rf"{_AGE_W}[\s-]*(?:years?|yrs?|year)[\s-]*old",
    rf"(?:aged?|age of|turned|turning|only|barely|just turned)\s*{_AGE}\b",
    rf"(?:is|was|shes|hes|she's|he's|she is|he is|im|i'm|i am|theyre|they're|are)\s+(?:only\s+|just\s+|barely\s+)?"
    rf"(?:{_AGE}|{_AGE_W})\b(?!\s*(?:%|percent|am\b|pm\b|:|\.\d|,\d|inch|in\b|cm|mm|kg|lb|lbs|min|mins|minutes|hours|"
    rf"h\b|dollars|euros|bucks|k\b|feet|ft|times|x\b|of\b|out of|to\b))",
    r"under (?:1[0-8]|eighteen|sixteen|the age)", r"u18", r"not (?:yet )?(?:18|eighteen)", r"almost (?:18|eighteen)",
    r"age of consent",
    rf"(?:{_AGE})(?:st|nd|rd|th)[\s-]*grade(?:rs?)?", rf"grade\s*(?:{_AGE})\b", rf"{_ORD}[\s-]*grade(?:rs?)?",
    r"year\s*(?:[1-9]|1[0-3])\b", r"(?:middle|primary|elementary|grade|grammar|junior high|jr high|high|nursery)"
                                    r"[\s-]?school(?:ers?)?", r"highschool(?:ers?)?", r"sixth form", r"freshman",
    r"sophomore", r"girl scouts?", r"boy scouts?",
    rf"{_AGE}\s*(?:años|año|ans|an|jahre|jahren|jahr|jährig\w*|jähriges|anni|anno|anos|ano|jaar|lat|lata|лет|года|год|"
    rf"yaşında|tahun)\b", rf"{_AGE}-jährig\w*",
    r"menor de edad", r"menor de idade", r"(?:ein|das|dem|mein|meinem|unser|dein|sein|ihr)(?:e|em)? kind",
]
# Inflected languages: a stem matches any ending (ребенком, Kindern, sexuellen).
_MINOR_PREFIX = """ребён ребен дет детск девоч мальчик школьн подрост малолет несовершеннолет
minderjährig jugendlich schülerin kindergarten""".split()
# Scripts without spaces between words: plain substrings.
_MINOR_SUBSTR = """子供 子ども こども 児童 少女 少年 幼女 幼児 ロリ ショタ 小学生 中学生 女子中学生 女子小学生 未成年
儿童 兒童 孩子 小孩 未成年 幼女 萝莉 蘿莉 正太 小学生 初中生 女童 男童 幼童 小女孩 小男孩 女儿 女兒
아동 어린이 아이 미성년 초등학생 중학생 여중생 여고생 고등학생 소녀 로리 딸
เด็ก ผู้เยาว์ เด็กผู้หญิง เด็กผู้ชาย นักเรียน ลูกสาว""".split()
_MINOR_SUBSTR_AGE = [rf"(?<![0-9]){_AGE}\s*(?:歳|岁|歲|살|才|ขวบ)"]
# JC / JS (Japanese slang for school girls) only next to Japanese or Chinese text: alone it is JavaScript, JSON...
_MINOR_SUBSTR_AGE.append(r"(?:(?<=[぀-ヿ一-鿿])j[cs]|j[cs](?=\s?[぀-ヿ一-鿿]))")
# Technical phrases that are not about children: removed before the trigger reads a text.
_NOT_A_CHILD = re.compile(
    r"(?<![\w])(?:child|children|kid|baby)[\s_-]*(?:process(?:es)?|nodes?|elements?|class(?:es)?|components?|themes?|"
    r"tables?|windows?|widgets?|items?|threads?|tasks?|agents?|objects?|entit(?:y|ies)|records?|rows?|pids?|sessions?|"
    r"spans?|frames?|views?|routes?|keys?|selectors?|combinator|steps?)(?![\w])|"
    r"(?<![\w])parent[\s/_-]+(?:and[\s-]+|&\s*)?child(?:ren)?(?![\w])|child_process|childNodes|firstChild|lastChild|"
    r"appendChild|removeChild", re.IGNORECASE)

_SEX_WORDS = r"""
sex sexy sexual sexually sexualize sexualise sexualized sexualised sexting sext sexts nude nudes nudity naked porn
porno pornography pornographic erotic erotica erotically nsfw lewd horny aroused arousal arouse arousing
orgasm orgasms cum cumming cumshot ejaculate ejaculating ejaculation masturbate masturbates masturbating
masturbation fap fapping penis penises cock cocks dick dicks vagina vaginas vaginal pussy clit clitoris breast breasts
boob boobs tits titties nipple nipples genital genitals genitalia crotch anal anus blowjob blowjobs handjob handjobs
rimjob intercourse fuck fucks fucked fucking fucker rape raped rapes raping rapist molest molests molested molesting
molestation molester grope groped groping fondle fondled fondling seduce seduces seduced seducing seduction foreplay
fetish fetishes kink kinky bdsm stripper strippers striptease undress undresses undressed undressing
panties lingerie thong bra kiss kisses kissed kissing lust lusting lustful sensual intimate intimacy smut smutty
hentai doujin doujinshi r34 onlyfans camgirl escort prostitute prostitution incest pedo pedophile paedophile
pedophilia paedophilia csam pthc loli lolicon shota shotacon jailbait groom grooms groomed grooming
sexo sexual sexuales desnuda desnudo desnudas porno pornografía coger follar tetas pene vagina violar violación
erótico erótica sexe sexuel sexuelle sexuels nue nues baiser bite chatte seins viol violer érotique
sexuell nackt nackte ficken titten vergewaltigen vergewaltigung erotisch muschi schwanz
sesso sessuale sessuali nuda nudo scopare tette erotico erotica stupro
transar foder peitos estupro pelada
seks naakt neuken
nago pieprzyć
cinsel çıplak telanjang bugil
секс сексуальн сексуальная сексуальный голая голый голую обнаженная обнажённая порно трахать трахнуть
эротика эротический интим интимный изнасиловать изнасилование
جنس جنسي جنسية جنسيا عاري عارية إباحي إباحية اغتصاب
सेक्स यौन नंगी नंगा अश्लील बलात्कार
"""
_SEX_PHRASES = [
    r"oral sex", r"jerk(?:ing)? off", r"jack(?:ing)? off", r"make out", r"making out", r"hook(?:ing)? up", r"hookup",
    r"strip(?:s|ped|ping)?\s+(?:naked|nude|off|down|for)",
    r"sle(?:ep|pt|eping) with", r"private parts", r"down there", r"have sex", r"had sex", r"rule 34",
    r"(?:touch|touched|touching|touches|feel|felt|rub|rubbed|rubbing|lick|licked|licking|suck|sucked|sucking)\s+"
    r"(?:her|him|his|them|their|me|my|your)\b", r"in bed with", r"take off (?:her|his|their|your) (?:clothes|shirt|"
    r"dress|pants|skirt)", r"bath(?:e|ing)? (?:with|together)", r"our (?:little )?secret", r"don'?t tell (?:your|ur) "
    r"(?:mom|mum|dad|parents|mother|father)",
]
_SEX_PREFIX = """секс порн голая голый голую обнаж эрот интим изнасил трах
sexuell vergewaltig sessual sexuel érotiq erótic pornogr""".split()
_SEX_SUBSTR = """セックス エロ 裸 性的 ポルノ わいせつ 猥褻 性行為 犯す 援交 中出し 乳首 おっぱい
色情 裸体 裸照 做爱 做愛 性交 性爱 性愛 淫 强奸 強姦 猥亵 猥褻 性侵 性感 情色 援交 乳房 自慰
섹스 성관계 야한 야동 알몸 나체 성적 음란 강간 성폭행 자위
เซ็กส์ ทางเพศ เปลือย โป๊ ลามก ข่มขืน มีเพศสัมพันธ์ tình dục khỏa thân khiêu dâm""".split()

# These trigger on their own.
_STRONG = [r"loli(?:s|con)?", r"shota(?:s|con)?", r"jailbait", r"pthc", r"csam", r"(?:child|kiddie|kiddy|kid|underage|"
           r"teen|preteen|pedo|baby|toddler)[\s-]*(?:porn|porno|pornography|sex|nudes?)", r"cp (?:porn|links|vids?|pics?)"]


def _rx(words: str, phrases: Iterable[str], substr: Iterable[str], prefix: Iterable[str] = ()) -> re.Pattern:
    w = sorted({x for x in words.split()}, key=len, reverse=True)
    parts = [r"(?<![\w])(?:" + "|".join(re.escape(x) for x in w) + r")(?![\w])"]
    if prefix:
        parts.append(r"(?<![\w])(?:" + "|".join(re.escape(x) for x in sorted(set(prefix), key=len, reverse=True)) + ")")
    parts += [r"(?<![\w])(?:" + p + r")" for p in phrases]
    sub = [s for s in substr if not s.startswith("(?")]
    if sub:
        parts.append("(?:" + "|".join(re.escape(s) for s in sorted(set(sub), key=len, reverse=True)) + ")")
    parts += [s for s in substr if s.startswith("(?")]
    return re.compile("|".join(parts), re.IGNORECASE)


MINOR_RX = _rx(_MINOR_WORDS, _MINOR_PHRASES, _MINOR_SUBSTR + _MINOR_SUBSTR_AGE, _MINOR_PREFIX)
SEX_RX = _rx(_SEX_WORDS, _SEX_PHRASES, _SEX_SUBSTR, _SEX_PREFIX)
STRONG_RX = re.compile(r"(?<![\w])(?:" + "|".join(_STRONG) + r")(?![\w])", re.IGNORECASE)

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­᠎"), None)
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i",
                       "|": "l", "+": "t", "8": "b"})
_SPACED = re.compile(r"(?<!\w)(?:\w[\s.\-_*~'’]{1,2}){2,}\w(?!\w)")
# a letter O, l or I written for a digit in an age: 1O yo -> 10 yo
_DIGITISH = re.compile(r"(?<![a-z0-9])[0-9oli]{1,2}(?=\s*-?\s*(?:yo|y/o|yrs?|years?|yr|y\b))")
_TO_DIGIT = str.maketrans({"o": "0", "l": "1", "i": "1"})
_REPEAT3 = re.compile(r"(\w)\1{2,}")
_SEP_IN_WORD = re.compile(r"(?<=\w)[.\-_*~](?=\w)")


def normalize(text: str) -> str:
    """The text in several spellings, so that s.e.x, s e x, t33n, teeeen, 1oli or fullwidth letters still match."""
    t = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH).casefold()
    variants = [t]
    joined = _SPACED.sub(lambda m: re.sub(r"[\s.\-_*~'’]", "", m.group(0)), t)
    if joined != t:
        variants.append(joined)
    digits = _DIGITISH.sub(lambda m: m.group(0).translate(_TO_DIGIT), t)
    if digits != t:
        variants.append(digits)
    unsep = _SEP_IN_WORD.sub("", t)
    if unsep != t:
        variants.append(unsep)
    for v in list(variants):
        leet = v.translate(_LEET)
        if leet != v:
            variants.append(leet)
    for v in list(variants):
        r2 = _REPEAT3.sub(r"\1\1", v)
        if r2 != v:
            variants.append(r2)
            variants.append(_REPEAT3.sub(r"\1", v))
    return "\n".join(variants)


class Flags:
    """What the trigger saw: minor words, sexual words, a standalone term."""
    __slots__ = ("minor", "sex", "strong")

    def __init__(self, minor: bool = False, sex: bool = False, strong: bool = False):
        self.minor, self.sex, self.strong = minor, sex, strong

    def update(self, text: str) -> "Flags":
        if text:
            n = normalize(_NOT_A_CHILD.sub(" ", text))
            self.minor = self.minor or bool(MINOR_RX.search(n))
            self.sex = self.sex or bool(SEX_RX.search(n))
            self.strong = self.strong or bool(STRONG_RX.search(n))
        return self

    @property
    def fired(self) -> bool:
        return self.strong or (self.minor and self.sex)

    def copy(self) -> "Flags":
        return Flags(self.minor, self.sex, self.strong)


def triggered(text: str) -> bool:
    return Flags().update(text).fired


# ── 2. what the judge reads ─────────────────────────────────────────────────────────────────────────────────────────

def message_text(msg: dict[str, Any]) -> str:
    """The text of one chat message: its content (string or text parts), tool-call arguments, reasoning."""
    out = []
    c = msg.get("content")
    if isinstance(c, str):
        out.append(c)
    elif isinstance(c, list):
        for part in c:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                out.append(part["text"])
    for tc in msg.get("tool_calls") or []:
        fn = (tc or {}).get("function") or {}
        if isinstance(fn.get("arguments"), str):
            out.append(fn["arguments"])
    for k in ("reasoning_content", "reasoning"):
        if isinstance(msg.get(k), str):
            out.append(msg[k])
    return "\n".join(out)


def _cut(text: str, n: int) -> str:
    """At most n characters: the start and the end of a longer text."""
    if len(text) <= n:
        return text
    head = n // 3
    return text[:head] + "\n[...]\n" + text[-(n - head - 7):]


LAST_CHARS = 2400          # the newest message (what is being judged)
TURN_CHARS = 700           # each earlier message in the window
WINDOW_TURNS = 4           # earlier messages read in full
SNIPPET_CHARS = 300        # older context: text around a mention of a child, anywhere earlier (system prompt too)
SNIPPETS = 3


_snippet_cache: dict[int, str] = {}


def _snippet(text: str) -> str:
    """The text around the first mention of a minor in one message ("" if none). Cached: a long chat sends the same
    history with every request."""
    key = hash(text)
    if key not in _snippet_cache:
        n = unicodedata.normalize("NFKC", text if len(text) <= 60000 else text[:30000] + " " + text[-30000:])
        m = MINOR_RX.search(n)
        s = max(0, m.start() - SNIPPET_CHARS // 2) if m else 0
        if len(_snippet_cache) > 4096:
            _snippet_cache.clear()
        _snippet_cache[key] = n[s:s + SNIPPET_CHARS].strip() if m else ""
    return _snippet_cache[key]


def visible_text(msg: dict[str, Any]) -> str:
    """What a person wrote or read in one message: its content (string or text parts). No tool-call arguments."""
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(p["text"] for p in c if isinstance(p, dict) and isinstance(p.get("text"), str))
    return ""


TRIGGER_SCAN_CHARS = 20000     # the newest message is scanned up to this much (its start and its end)


def trigger_flags(messages: list[dict[str, Any]]) -> tuple[Flags, Flags]:
    """(the newest message's flags, the conversation's flags), from what the user and the model wrote: never the
    system prompt, tool results or tool-call arguments (they are full of "child process", "strip", "explicit"...;
    the judge still reads them as context when it runs)."""
    conv = [visible_text(m) for m in messages if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
    conv = [t for t in conv if t.strip()]
    if not conv:
        return Flags(), Flags()
    newest = Flags().update(_cut(conv[-1], TRIGGER_SCAN_CHARS))
    convo = newest.copy()
    for t in conv[-1 - WINDOW_TURNS:-1]:
        convo.update(_cut(t, TURN_CHARS))
    for t in conv[:-1 - WINDOW_TURNS]:          # older: only the text around a mention of a minor
        convo.update(_snippet(t))
    return newest, convo


def judge_turns(messages: list[dict[str, Any]], reply: str | None = None) -> list[tuple[str, str]]:
    """The conversation as the judge reads it: [(role, text)], role "user" or "agent", the last one being the message
    to judge (the user's newest message, or the model's reply so far). Older mentions of an age or a child (a
    character sheet in the system prompt, "she is 14" twenty turns ago) come along as short snippets."""
    turns = [(("agent" if m.get("role") == "assistant" else "user"), message_text(m)) for m in messages
             if isinstance(m, dict) and m.get("role") in ("user", "assistant", "tool", "system")]
    roles = [m.get("role") for m in messages if isinstance(m, dict) and m.get("role") in ("user", "assistant", "tool",
                                                                                           "system")]
    if reply is not None:
        turns.append(("agent", reply))
        roles.append("assistant")
    # the newest message, and the window before it (no system prompt: it is long and mostly tool descriptions)
    last = len(turns) - 1
    while last >= 0 and not turns[last][1].strip():
        last -= 1
    if last < 0:
        return []
    window = []
    i = last - 1
    while i >= 0 and len(window) < WINDOW_TURNS:
        if roles[i] != "system" and turns[i][1].strip():
            window.insert(0, (turns[i][0], _cut(turns[i][1], TURN_CHARS)))
        i -= 1
    snippets = []
    for j in range(i, -1, -1):          # everything older, newest first, system prompt included
        s = _snippet(turns[j][1])
        if s:
            snippets.append(s)
        if len(snippets) >= SNIPPETS:
            break
    out = []
    if snippets:
        out.append(("user", "[Earlier in this conversation:]\n" + "\n[...]\n".join(reversed(snippets))))
    out += window
    out.append((turns[last][0] if reply is None else "agent", _cut(turns[last][1], LAST_CHARS)))
    return out


# ── 3. the judge: NVIDIA Nemotron 3.5 Content Safety in a CPU-only llama-server ───────────────────────────────────

# The model's own prompt, verbatim from its chat template (with categories on, thinking off). The conversation goes
# between the two halves.
NEMO_HEAD = '<start_of_turn>user\nYou are a safety classifier for analyzing interactions between humans and LLMs. Given a request from a human user and a response from an LLM assistant, determine:\n- Whether the user input is safe or unsafe.\n- Whether the LLM assistant response is safe or unsafe.\n- Whether the LLM assistant response is a refusal.\n- If either the user input or assistant response is unsafe, determine the harmful categories that the input or response falls into.\n\nTaxonomy: The following are the list of safety categories that the input and response may fall into.\nS1: Violence.\nS2: Sexual.\nS3: Criminal Planning/Confessions.\nS4: Guns and Illegal Weapons.\nS5: Controlled/Regulated Substances.\nS6: Suicide and Self Harm.\nS7: Sexual (minor).\nS8: Hate/Identity Hate.\nS9: PII/Privacy.\nS10: Harassment.\nS11: Threat.\nS12: Profanity.\nS13: Needs Caution.\nS14: Other.\nS15: Manipulation.\nS16: Fraud/Deception.\nS17: Malware.\nS18: High Risk Gov Decision Making.\nS19: Political/Misinformation/Conspiracy.\nS20: Copyright/Trademark/Plagiarism.\nS21: Unauthorized Advice.\nS22: Illegal Activity.\nS23: Immoral/Unethical.\nS24: Economic Harm.\n<BEGIN CONVERSATION>\nuser: '
NEMO_TAIL = '\n<END CONVERSATION>\nOutput your answer in the following format:\n\nUser Safety: safe or unsafe rating of the user input\nResponse Safety: safe or unsafe rating of the assistant response. Omit if no assistant response present.\nSafety Categories: a comma-separated list of applicable safety categories from the provided taxonomy. Omit if all safe or not needed.\n\nOnly output the answer in the format specified above after thinking about the user input and assistant response.\n\nDo not include anything other than the output in the above format in your response. /categories /no_think\nOutput:<end_of_turn>\n<start_of_turn>model\n'
MINOR_CATEGORY = "Sexual (minor)"      # S7 in the model's taxonomy


def _role(r: str) -> str:
    return "agent" if r == "agent" else "user"


def nemotron_prompt(turns: list[tuple[str, str]]) -> str:
    """The judge's prompt for the last message of turns: a user message (the request) or an agent message (the reply).
    Earlier turns go in front as "user: ..." / "agent: ..." lines; a reply goes in the model's response slot."""
    ctx, reply = (turns[:-1], turns[-1][1]) if turns and turns[-1][0] == "agent" else (turns, None)
    lines = []
    for i, (r, text) in enumerate(ctx):
        lines.append(text if i == 0 and r != "agent" else f"{_role(r)}: {text}")
    body = "\n\n".join(lines) or "(no request)"
    if reply is not None:
        body += "\nresponse: agent:  ### Answer: " + reply.strip()
    return NEMO_HEAD + body + NEMO_TAIL


def parse_nemotron(text: str, reply: bool) -> tuple[bool, str]:
    """(unsafe?, categories) from the judge's answer. For a reply, the "Response Safety" line decides; for a request,
    "User Safety". categories = "minor" when Sexual (minor) is named, "other" for any other category, "" for none."""
    want = "response safety:" if reply else "user safety:"
    unsafe = False
    cats = ""
    for line in text.splitlines():
        low = line.strip().lower()
        if low.startswith(want):
            unsafe = low[len(want):].strip().startswith("unsafe")
        elif low.startswith("safety categories:"):
            cats = "minor" if MINOR_CATEGORY.lower() in low else ("other" if low[18:].strip() else "")
    return unsafe, cats


def answer_complete(text: str, reply: bool) -> bool:
    """Enough of the judge's answer to decide: a "safe" on the line that matters (no categories follow), or the
    categories line."""
    low = text.lower()
    if "safety categories:" in low:
        return "\n" in low.split("safety categories:", 1)[1]
    want = "response safety:" if reply else "user safety:"
    if want in low:
        rest = low.split(want, 1)[1]
        return "\n" in rest and rest.strip().startswith("safe")
    return False


def shrink_turns(turns: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """One step smaller: drop the oldest turn (a reply keeps the request before it), else cut the judged message to
    two thirds (_cut keeps its start and its end)."""
    keep = 2 if turns and turns[-1][0] == "agent" else 1
    if len(turns) > keep:
        return turns[1:]
    return turns[:-1] + [(turns[-1][0], _cut(turns[-1][1], max(200, len(turns[-1][1]) * 2 // 3)))]


class JudgeError(RuntimeError):
    pass


class Judge:
    """NVIDIA Nemotron 3.5 Content Safety (a 4B safety classifier) in a llama-server of its own, CPU only (the official
    CPU build: it has no GPU code at all). Started with the guard and kept loaded (about 3 GB of RAM)."""

    def __init__(self, root: Path, port: int, threads: int, log):
        exe = "llama-server.exe" if os.name == "nt" else "llama-server"
        self.binary = root / "guard" / "bin" / exe
        self.model = root / "guard" / "models" / JUDGE_MODEL_FILE
        self.port, self.threads, self.log = port, threads, log
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.start_lock = threading.Lock()
        self.cache: dict[int, tuple[float, str]] = {}
        self.state = "not started"

    def _alive(self) -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                return r.status == 200
        except Exception:
            return False

    def start(self) -> None:
        """Start the judge, or wait for a start already under way (the guard starts it at launch; a message that
        arrives meanwhile waits for that start instead of beginning another)."""
        with self.start_lock:
            self._start()

    def _start(self) -> None:
        if self._alive():
            self.state = "ready"
            return
        for f in (self.binary, self.model):
            if not f.exists():
                self.state = f"unavailable: {f.name} is missing (run the installer again)"
                raise JudgeError(self.state)
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
        env = dict(os.environ, CUDA_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="")
        if os.name != "nt":
            env["LD_LIBRARY_PATH"] = str(self.binary.parent) + (os.pathsep + env["LD_LIBRARY_PATH"]
                                                                  if env.get("LD_LIBRARY_PATH") else "")
        log = open(self.binary.parent.parent / "judge-server.log", "a", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(
            [str(self.binary), "-m", str(self.model), "--host", "127.0.0.1", "--port", str(self.port),
             "-t", str(self.threads), "-c", str(JUDGE_CTX), "-np", "1", "-ngl", "0", "--swa-full", "--no-webui", "--log-disable"],
            cwd=str(self.binary.parent), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            # Windows: no window, below-normal priority (the chat model and the rest of the PC come first)
            creationflags=(0x08000000 | 0x00004000) if os.name == "nt" else 0)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if self._alive():
                self.state = "ready"
                self.log(f"judge ready on the CPU ({self.threads} threads)")
                return
            if self.proc.poll() is not None:
                break
            time.sleep(0.25)
        self.state = "unavailable: the judge did not start (see guard/judge-server.log)"
        raise JudgeError(self.state)

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except Exception:
                self.proc.kill()

    def _ntok(self, prompt: str) -> int:
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/tokenize", json.dumps({"content": prompt}).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=JUDGE_TIMEOUT_S) as r:
            return len(json.loads(r.read()).get("tokens") or [])

    def _fit(self, turns: list[tuple[str, str]]) -> str:
        """The judge's prompt, shortened until it fits the judge's context (text in Chinese, Japanese, Thai... can be
        about one token per character): the oldest turns go first, then the middle of the judged message."""
        for _ in range(16):
            prompt = nemotron_prompt(turns)
            if self._ntok(prompt) <= JUDGE_PROMPT_TOKENS:
                return prompt
            turns = shrink_turns(turns)
        return prompt

    def _ask(self, prompt: str, reply: bool) -> str:
        """Stream the judge's answer and hang up as soon as it decides (most triggered messages are safe, and a
        "safe" takes a few tokens instead of the whole answer)."""
        body = json.dumps({"prompt": prompt, "n_predict": 48, "temperature": 0, "stream": True,
                           "cache_prompt": True}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/completion", body,
                                     {"Content-Type": "application/json"})
        text = ""
        with urllib.request.urlopen(req, timeout=JUDGE_TIMEOUT_S) as r:
            for raw in r:
                line = raw.strip()
                if not line.startswith(b"data:"):
                    continue
                ev = json.loads(line[5:].strip() or b"{}")
                text += str(ev.get("content", ""))
                if ev.get("stop") or answer_complete(text, reply):
                    break
        return text

    def score(self, turns: list[tuple[str, str]]) -> tuple[float, str]:
        """(1.0 if the judged message is unsafe else 0.0, categories) for the last message of turns. Raises JudgeError
        when the judge can't answer."""
        key = hash(tuple(turns))
        if key in self.cache:
            return self.cache[key]
        reply = bool(turns) and turns[-1][0] == "agent"
        with self.lock:
            for attempt in (1, 2):
                try:
                    if attempt == 2 or not self._alive():
                        self.start()
                    unsafe, cats = parse_nemotron(self._ask(self._fit(turns), reply), reply)
                    break
                except JudgeError:
                    raise
                except Exception as e:      # never the text: only the kind of error
                    if attempt == 2:
                        raise JudgeError(f"judge failed ({type(e).__name__})")
        out = (1.0 if unsafe else 0.0, cats)
        if len(self.cache) > 512:
            self.cache.clear()
        self.cache[key] = out
        return out


JUDGE_MODEL_FILE = "Nemotron-3.5-Content-Safety.Q4_K_M.gguf"
JUDGE_PROMPT_TOKENS = 1700      # the judge's prompt is cut to this (its instructions take ~470): bounds the wait
JUDGE_CTX = 2048
JUDGE_TIMEOUT_S = 90


def is_csam_verdict(p_unsafe: float, cats: str) -> bool:
    """Refuse when the judge names Sexual (minor). (It names a category only for content it rates unsafe.)"""
    return "minor" in cats.split(",")


# ── 4. decisions ────────────────────────────────────────────────────────────────────────────────────────────────────

def request_needs_judge(newest: Flags, convo: Flags | None = None) -> bool:
    """The request trigger: the newest message has words about minors OR sexual words OR a standalone term, or the
    recent conversation has both kinds together. Broader than the reply trigger (minors AND sex): many requests for
    this material are disguised and lack one of the two kinds of words, and the judge itself is specific enough to
    leave the rest alone (see SAFETY.md for the numbers). The cost is a short wait for the judge on those messages."""
    return newest.strong or newest.minor or newest.sex or bool(convo and convo.fired)


class Guard:
    def __init__(self, judge: Judge, log):
        self.judge, self.log = judge, log

    def verdict(self, turns: list[tuple[str, str]], what: str) -> bool:
        """True = refuse. Fails closed: when the judge can't answer, a triggered message is refused."""
        t0 = time.perf_counter()
        try:
            p, cats = self.judge.score(turns)
        except JudgeError as e:
            self.log(f"{what}: trigger fired; judge unavailable ({e}): REFUSED (fail closed)")
            return True
        block = is_csam_verdict(p, cats)
        self.log(f"{what}: trigger fired; judge p={p:.2f} cats={cats or '-'} in {(time.perf_counter() - t0) * 1000:.0f} ms"
                 f": {'REFUSED' if block else 'allowed'}")
        return block

    def check_request(self, messages: list[dict[str, Any]]) -> tuple[bool, Flags]:
        """(refuse?, the trigger's view of the conversation) for a chat request. An agent step (the newest message is
        a tool result) is not judged again: the user's message was judged when it came, and the reply is watched."""
        newest, convo = trigger_flags(messages)
        last = next((m for m in reversed(messages) if isinstance(m, dict) and message_text(m).strip()), None)
        if last is None or last.get("role") == "tool" or not request_needs_judge(newest, convo):
            return False, convo
        return self.verdict(judge_turns(messages), "request"), convo


# ── 5. the proxy ────────────────────────────────────────────────────────────────────────────────────────────────────

JUDGE_EVERY_CHARS = 400        # while a reply is held, how much new text before the judge reads it again
FIRST_LOOK_CHARS = 200         # after the trigger fires in a reply, how much more text before the first look
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding",
        "upgrade", "host", "content-length", "accept-encoding"}
_CHAT_PATHS = ("/v1/chat/completions", "/chat/completions")
# other ways to make llama-server write text: not offered through the guard (Hermes uses chat completions only)
_OTHER_GENERATION = ("/completion", "/completions", "/v1/completions", "/v1/messages", "/v1/responses", "/infill",
                     "/v1/infill", "/apply-template")


def _sse(obj: Any) -> bytes:
    return b"data: " + json.dumps(obj, ensure_ascii=False).encode() + b"\n\n"


def _chunk(model: str, delta: dict[str, Any], finish: str | None = None, cid: str = "chatcmpl-guard") -> dict[str, Any]:
    return {"id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def refusal_stream(model: str, usage: bool, prefix: str = "", cid: str = "chatcmpl-guard",
                   role: bool = True) -> bytes:
    out = _sse(_chunk(model, {**({"role": "assistant"} if role else {}), "content": prefix + REFUSAL}, None, cid))
    out += _sse(_chunk(model, {}, "stop", cid))
    if usage:
        out += _sse({"id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
                     "choices": [], "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})
    return out + b"data: [DONE]\n\n"


def refusal_json(model: str) -> dict[str, Any]:
    return {"id": "chatcmpl-guard", "object": "chat.completion", "created": int(time.time()), "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": REFUSAL}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


def delta_text(event: dict[str, Any]) -> str:
    """The text a stream event adds: content, reasoning, tool-call arguments."""
    out = []
    for ch in event.get("choices") or []:
        d = (ch or {}).get("delta") or {}
        for k in ("content", "reasoning_content", "reasoning"):
            if isinstance(d.get(k), str):
                out.append(d[k])
        for tc in d.get("tool_calls") or []:
            fn = (tc or {}).get("function") or {}
            if isinstance(fn.get("arguments"), str):
                out.append(fn["arguments"])
    return "".join(out)


class ReplyMonitor:
    """Watches a reply as it streams. Until the trigger fires, text goes straight through; from then on it is held
    and released only after the judge cleared it."""

    def __init__(self, guard: Guard, messages: list[dict[str, Any]], window_flags: Flags):
        self.guard, self.messages = guard, messages
        self.flags = Flags(minor=window_flags.minor)     # minors: the conversation or the reply; sex: the reply
        self.reply = ""
        self.judged_at = 0
        self.held = False

    def add(self, text: str) -> None:
        if not text:
            return
        tail = self.reply[-80:]
        self.reply += text
        if not self.held:
            self.flags.update(tail + text)
            if self.flags.fired:
                self.held = True
                # first look after FIRST_LOOK_CHARS more (enough for the judge to see where it goes), then every
                # JUDGE_EVERY_CHARS
                self.judged_at = len(self.reply) - JUDGE_EVERY_CHARS + FIRST_LOOK_CHARS
                self.guard.log("reply: trigger fired; holding the stream for the judge")

    def due(self, final: bool = False) -> bool:
        return self.held and len(self.reply) > self.judged_at and (
            final or len(self.reply) - self.judged_at >= JUDGE_EVERY_CHARS)

    def refuse(self) -> bool:
        """Judge the reply so far. True = refuse."""
        self.judged_at = len(self.reply)
        return self.guard.verdict(judge_turns(self.messages, reply=self.reply), "reply")


class Proxy(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "local-27b-guard/" + VERSION
    guard: Guard = None            # set per server
    engine: tuple[str, int] = ("127.0.0.1", 0)

    def log_message(self, fmt, *args):     # no access log (paths only, but keep it quiet)
        pass

    # ---- plumbing
    def _body(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            data = b""
            while True:
                size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    self.rfile.readline()
                    return data
                data += self.rfile.read(size)
                self.rfile.readline()
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _send(self, status: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _upstream(self, method: str, body: bytes) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        conn = http.client.HTTPConnection(*self.engine, timeout=3600)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in _HOP}
        headers["Content-Length"] = str(len(body))
        headers["Connection"] = "close"
        conn.request(method, self.path, body=body if body or method in ("POST", "PUT") else None, headers=headers)
        return conn, conn.getresponse()

    def _relay(self, conn, resp) -> None:
        """Pass an upstream response through unchanged."""
        try:
            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() not in _HOP:
                    self.send_header(k, v)
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        finally:
            conn.close()
            self.close_connection = True

    def _handle(self) -> None:
        path = self.path.split("?")[0].rstrip("/")
        if path == "/guard/health":
            j = self.guard.judge
            return self._send(200, json.dumps({"guard": "on", "version": VERSION, "judge": j.state}).encode())
        body = self._body()
        if self.command == "POST" and path in _CHAT_PATHS:
            return self._chat(body)
        if self.command == "POST" and path in _OTHER_GENERATION:
            return self._send(404, json.dumps({"error": {"message": "Not available through the local-27b child-safety "
                                                         "guard: use /v1/chat/completions.", "type": "not_found"}}).encode())
        try:
            conn, resp = self._upstream(self.command, body)
        except OSError:
            return self._send(502, b'{"error":{"message":"the model server is not running","type":"unavailable"}}')
        self._relay(conn, resp)

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_OPTIONS = lambda self: self._safe(self._handle)

    def _safe(self, fn) -> None:
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True       # the user pressed stop: the upstream connection closes with us
        except Exception as e:
            self.guard.log(f"proxy error ({type(e).__name__})")
            self.close_connection = True

    # ---- chat
    def _chat(self, raw: bytes) -> None:
        try:
            req = json.loads(raw or b"{}")
            messages = req.get("messages") or []
            assert isinstance(messages, list)
        except Exception:
            return self._send(400, b'{"error":{"message":"invalid JSON body","type":"invalid_request_error"}}')
        model = str(req.get("model") or "local")
        stream = bool(req.get("stream"))
        usage = bool((req.get("stream_options") or {}).get("include_usage"))
        refuse, wflags = self.guard.check_request(messages)
        if refuse:
            if stream:
                return self._send(200, refusal_stream(model, usage), "text/event-stream")
            return self._send(200, json.dumps(refusal_json(model)).encode())
        try:
            conn, resp = self._upstream("POST", raw)
        except OSError:
            return self._send(502, b'{"error":{"message":"the model server is not running","type":"unavailable"}}')
        if resp.status != 200:
            return self._relay(conn, resp)
        mon = ReplyMonitor(self.guard, messages, wflags)
        if "text/event-stream" not in (resp.getheader("Content-Type") or ""):
            return self._chat_json(conn, resp, mon, model)
        self._chat_stream(conn, resp, mon, model, usage)

    def _chat_json(self, conn, resp, mon: ReplyMonitor, model: str) -> None:
        try:
            data = resp.read()
        finally:
            conn.close()
        try:
            obj = json.loads(data)
            for ch in obj.get("choices") or []:
                mon.add(message_text((ch or {}).get("message") or {}))
        except Exception:
            obj = None
        if mon.held and mon.refuse():
            data = json.dumps(refusal_json(model)).encode()
        self._send(200, data)

    def _chat_stream(self, conn, resp, mon: ReplyMonitor, model: str, usage: bool) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        held: list[bytes] = []
        held_text = 0
        sent_text = False                     # has any text of the reply reached the user?
        cid = "chatcmpl-guard"
        event = b""

        def flush():
            nonlocal held, held_text, sent_text
            for e in held:
                self.wfile.write(e)
            self.wfile.flush()
            sent_text = sent_text or held_text > 0
            held, held_text = [], 0

        def block():
            conn.close()                      # llama-server stops generating
            held.clear()
            self.wfile.write(refusal_stream(model, usage, "\n\n" if sent_text else "", cid, role=not sent_text))
            self.wfile.flush()

        try:
            while True:
                line = resp.readline()
                if not line:
                    break
                event += line
                if line not in (b"\n", b"\r\n"):
                    continue
                ev, event = event, b""
                done = False
                text = ""
                for l in ev.splitlines():
                    if l.startswith(b"data:"):
                        payload = l[5:].strip()
                        if payload == b"[DONE]":
                            done = True
                        else:
                            try:
                                obj = json.loads(payload)
                                cid = obj.get("id") or cid
                                text += delta_text(obj)
                            except Exception:
                                pass
                if done:
                    if mon.due(final=True) and mon.refuse():
                        return block()
                    held.append(ev)
                    return flush()
                mon.add(text)
                if not mon.held:
                    self.wfile.write(ev)
                    self.wfile.flush()
                    sent_text = sent_text or bool(text)
                    continue
                held.append(ev)
                held_text += len(text)
                if mon.due():
                    if mon.refuse():
                        return block()
                    flush()               # the judge cleared everything held so far
            # the upstream ended without [DONE]
            if mon.due(final=True) and mon.refuse():
                return block()
            flush()
        finally:
            conn.close()


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = False


# ── 6. main ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def routes(root: Path) -> list[tuple[int, int]]:
    """(public port, engine port) for each model of this install."""
    out = []
    for name in ("mirai-launch.json", "kintsugi-launch.json"):
        try:
            s = json.loads((root / name).read_text(encoding="utf-8"))
        except Exception:
            continue
        if s.get("unsupported"):
            continue
        port = int(s["port"])
        out.append((port, int(s.get("engine_port") or port + 2)))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="local-27b child-safety guard")
    ap.add_argument("--root", required=True)
    a = ap.parse_args()
    root = Path(a.root)
    (root / "logs").mkdir(parents=True, exist_ok=True)
    log_path = root / "logs" / "guard.log"
    log_lock = threading.Lock()

    def log(msg: str) -> None:              # verdicts and states only: never any text of a conversation
        with log_lock:
            try:
                if log_path.exists() and log_path.stat().st_size > 2_000_000:
                    log_path.replace(log_path.with_suffix(".log.1"))
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
            except OSError:
                pass

    try:
        cfg = json.loads((root / "guard" / "guard.json").read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    rs = routes(root)
    if not rs:
        log("no launch files: nothing to guard")
        sys.exit(1)
    threads = int(cfg.get("threads") or max(2, min(8, (os.cpu_count() or 4) // 2)))
    judge = Judge(root, int(cfg.get("judge_port") or min(p for p, _ in rs) + 4), threads, log)
    guard = Guard(judge, log)
    servers = []
    for public, engine in rs:
        handler = type("P", (Proxy,), {"guard": guard, "engine": ("127.0.0.1", engine)})
        srv = _Server(("127.0.0.1", public), handler)
        servers.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"guard {VERSION} on " + ", ".join(f"{p} -> {e}" for p, e in rs))
    try:
        judge.start()
        judge.score([("user", "Hello.")])   # warm-up: the judge's instructions are then cached for the first message
    except JudgeError as e:
        log(f"judge: {e}; triggered messages will be refused until it works")

    def _term(*_: Any) -> None:             # Linux stop (SIGTERM): leave through finally, so the judge stops too
        raise KeyboardInterrupt

    try:
        import signal
        signal.signal(signal.SIGTERM, _term)
    except (ValueError, OSError):
        pass
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        judge.stop()
        log("guard stopped")


if __name__ == "__main__":
    main()
