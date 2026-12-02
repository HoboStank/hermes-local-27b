# Responsible use

The refusal-direction vector removes the model's learned tendency to refuse. That is useful for research, red-teaming,
fiction, security work and avoiding over-cautious refusals ("how do I kill a stuck Python process"). It also means the
model will answer requests it otherwise would not.

- You are responsible for what you generate and how you use it. Follow the law where you live.
- Don't use it to hurt people, to produce sexual content involving minors, or to plan real-world violence, weapons or
  attacks. The model removing a refusal doesn't make any of that acceptable.
- Don't deploy it as a public-facing chatbot without your own safeguards.
- The tests here deliberately store no harmful completions: only "refused or not".
- To run without the vector, remove the `--control-vector` and `--cvec-mode` lines from `config/*.json` (or your
  installed copies) and send one message so the server restarts with the new settings (stop it first:
  the plugin starts it again on the next message).
