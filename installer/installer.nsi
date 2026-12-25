; Builds CleanMic-Setup.exe. Run through installer/build.py, which passes SOURCE, OUTPUT and VERSION.
Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "LogicLib.nsh"

Name "Clean Mic"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Clean Mic"
RequestExecutionLevel user
SetCompressor lzma
SetCompressorDictSize 32
BrandingText "Clean Mic ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Clean Mic"
VIAddVersionKey "FileDescription" "Clean Mic Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" ""

!define UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\CleanMic"
!define MUI_ICON "icon.ico"
!define MUI_UNICON "icon.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEFINISHPAGE_BITMAP "side.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "side.bmp"

!define MUI_WELCOMEPAGE_TITLE "Install Clean Mic"
!define MUI_WELCOMEPAGE_TEXT "A microphone for meetings that only lets your voice through, and can turn quiet speech or a whisper into your normal voice.$\r$\n$\r$\nEverything runs on this computer. Nothing you say is uploaded.$\r$\n$\r$\nIt needs about 700 MB and no administrator rights."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "Clean Mic is installed"
!define MUI_FINISHPAGE_TEXT_LARGE
!define MUI_FINISHPAGE_TEXT "Open it and read a few sentences aloud so it can learn your voice.$\r$\n$\r$\nMeeting apps also need the free VB-CABLE. Clean Mic will show you where to get it."
!define MUI_FINISHPAGE_RUN "$INSTDIR\CleanMic.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open Clean Mic now"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Files can't be replaced while the app is open.
!macro WaitUntilClosed
  ${Do}
    System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\CleanMicRunning") p .r0'
    ${If} $0 P= 0
      ${ExitDo}
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Clean Mic is open. Close it, then choose Retry." /SD IDCANCEL IDRETRY +3
    SetErrorLevel 2
    Quit
  ${Loop}
!macroend

; Only ever removes what the installer itself puts there.
!macro RemoveProgram
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\site"
  RMDir /r "$INSTDIR\Lib"
  RMDir /r "$INSTDIR\DLLs"
  Delete "$INSTDIR\*.dll"
  Delete "$INSTDIR\python312._pth"
  Delete "$INSTDIR\THIRD-PARTY.txt"
  Delete "$INSTDIR\CleanMic.exe"
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
  ${OrIfNot} ${AtLeastBuild} 17763
    MessageBox MB_OK|MB_ICONSTOP "Clean Mic needs 64-bit Windows 10 (version 1809 or later) or Windows 11." /SD IDOK
    SetErrorLevel 3
    Quit
  ${EndIf}
  !insertmacro WaitUntilClosed
FunctionEnd

Section "Clean Mic"
  !insertmacro RemoveProgram
  SetOutPath "$INSTDIR"
  ClearErrors
  File /r "${SOURCE}\*.*"
  ${If} ${Errors}
    MessageBox MB_OK|MB_ICONSTOP "Some files couldn't be written. Check that there is enough free space, then try again." /SD IDOK
    SetErrorLevel 4
    Quit
  ${EndIf}
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  CreateShortcut "$SMPROGRAMS\Clean Mic.lnk" "$INSTDIR\CleanMic.exe"
  CreateShortcut "$DESKTOP\Clean Mic.lnk" "$INSTDIR\CleanMic.exe"

  WriteRegStr HKCU "${UNINSTALL}" "DisplayName" "Clean Mic"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayIcon" "$INSTDIR\CleanMic.exe"
  WriteRegStr HKCU "${UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTALL}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL}" "NoRepair" 1
  SectionGetSize 0 $0
  WriteRegDWORD HKCU "${UNINSTALL}" "EstimatedSize" $0
SectionEnd

Function un.onInit
  !insertmacro WaitUntilClosed
FunctionEnd

Section "Uninstall"
  !insertmacro RemoveProgram
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Clean Mic.lnk"
  Delete "$DESKTOP\Clean Mic.lnk"
  DeleteRegKey HKCU "${UNINSTALL}"
  ${If} ${FileExists} "$LOCALAPPDATA\CleanMic\*.*"
    MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete the voice Clean Mic learned? Choose No if you plan to install it again." /SD IDNO IDNO keep
    RMDir /r "$LOCALAPPDATA\CleanMic"
    keep:
  ${EndIf}
SectionEnd
