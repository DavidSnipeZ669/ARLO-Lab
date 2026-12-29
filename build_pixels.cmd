@echo off
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
cl /nologo /O2 /LD /EHsc mc_pixels.cpp user32.lib dxgi.lib d3d11.lib /link /out:mc_pixels.dll
