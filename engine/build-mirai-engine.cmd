@echo off
rem Builds Cary Palmer's Mirai engine (mirai-s-ada\engine, branch serve/bundle-20261120) for this PC's RTX 5090.
rem Same CMake flags as mirai-s-ada\tooling\build_engine.bat, but uses the installed CUDA toolkit
rem and Visual Studio's own CMake/Ninja instead of pip wheels. Output: build\bin\llama-server.exe
setlocal
set "ROOT=%~dp0"
set "SRC=%ROOT%mirai-s-ada\engine"
if not defined MIRAI_OUT set "MIRAI_OUT=%ROOT%build"
set "OUT=%MIRAI_OUT%"
if not defined CUDA_PATH set "CUDA_PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.1"
for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR ( echo Visual Studio C++ tools not found & exit /b 1 )
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul
set "CMAKE_EXE=%VSDIR%\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
set "NINJA_EXE=%VSDIR%\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"
set "PATH=%CUDA_PATH%\bin;%CUDA_PATH%\bin\x64;%CUDA_PATH%\nvvm\bin;%PATH%"
if not defined MIRAI_CUDA_ARCH set MIRAI_CUDA_ARCH=native
if not defined MIRAI_JOBS set MIRAI_JOBS=12
echo CUDA %CUDA_PATH%  arch %MIRAI_CUDA_ARCH%  out %OUT%
if not exist "%OUT%\build.ninja" (
  "%CMAKE_EXE%" -S "%SRC%" -B "%OUT%" -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_MAKE_PROGRAM=%NINJA_EXE%" -DGGML_CUDA=ON "-DCMAKE_CUDA_ARCHITECTURES=%MIRAI_CUDA_ARCH%" -DGGML_CUDA_GRAPHS=ON -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_CURL=OFF -DGGML_RPC=OFF -DGGML_BLAS=OFF -DGGML_NATIVE=OFF -DGGML_CCACHE=OFF "-DCMAKE_CUDA_COMPILER=%CUDA_PATH%\bin\nvcc.exe" "-DCUDAToolkit_ROOT=%CUDA_PATH%"
  if errorlevel 1 exit /b 1
)
"%CMAKE_EXE%" --build "%OUT%" --target llama-server -j %MIRAI_JOBS%
