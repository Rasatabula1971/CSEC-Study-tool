@echo off
REM CSEC Study Partner - Desktop icon target.
REM
REM launch.bat copies this file to the PC (%LOCALAPPDATA%\CSEC Study\Open Study Tutor.bat)
REM and points the "CSEC Study" Desktop icon at the copy. It looks for the study drive
REM on every drive letter, so the icon keeps working when the SSD comes back as a
REM different letter (E:, F:, G: ...) and the icon never goes stale.
REM
REM The whole FOR block is parsed once before it runs, so launch.bat refreshing this
REM file while it is executing is harmless.
for %%D in (D E F G H I J K L M N O P Q R S T U V W X Y Z) do (
    if exist "%%D:\CSEC_AI_STUDY_PARTNER\Install Study Tutor.bat" (
        call "%%D:\CSEC_AI_STUDY_PARTNER\Install Study Tutor.bat"
        exit /b
    )
)
echo.
echo The study drive is not plugged in.
echo Plug it into this computer, wait a few seconds, then click the icon again.
echo.
pause
