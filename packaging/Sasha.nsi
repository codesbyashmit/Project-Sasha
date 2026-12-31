Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompress off
SetDatablockOptimize off

!include "MUI2.nsh"
!include "x64.nsh"

Name "Sasha"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Sasha"
InstallDirRegKey HKCU "Software\ProjectSasha" "InstallDir"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Sasha"
VIAddVersionKey "FileDescription" "Sasha desktop assistant installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Project Sasha contributors"

!define MUI_ABORTWARNING
!define MUI_ICON "${BRANDICON}"
!define MUI_UNICON "${BRANDICON}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\app\Sasha.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open Sasha"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This build of Sasha requires 64-bit Windows." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  SetShellVarContext current
  System::Call 'kernel32::OpenMutex(i 0x00100000, i 0, t "Local\ProjectSasha.Package.Running") p.r0'
  StrCmp $0 0 ready
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_ICONSTOP "Quit Sasha from its tray menu, then run Setup again." /SD IDOK
    Abort
  ready:
FunctionEnd

Function .onVerifyInstDir
  Call VerifyInstallDirectory
FunctionEnd

Function VerifyInstallDirectory
  ReadRegStr $2 HKCU "Software\ProjectSasha" "InstallDir"
  IfFileExists "$INSTDIR\.sasha-install" 0 new_directory
    StrCmp $INSTDIR $2 okay invalid
  new_directory:
    IfFileExists "$2\.sasha-install" invalid 0
    ClearErrors
    FindFirst $0 $1 "$INSTDIR\*"
    IfErrors okay
  scan:
    StrCmp $1 "" empty
    StrCmp $1 "." skip
    StrCmp $1 ".." skip
    FindClose $0
    Goto invalid
  skip:
    FindNext $0 $1
    IfErrors empty
    Goto scan
  empty:
    FindClose $0
  okay:
    Return
  invalid:
    Abort "Choose an empty folder or the existing Sasha installation directory."
FunctionEnd

Function RenameDirectoryWithRetry
  Pop $1
  Pop $0
  StrCpy $3 30
  retry:
    ClearErrors
    Rename "$0" "$1"
    IfErrors retry_later done
  retry_later:
    IntOp $3 $3 - 1
    StrCmp $3 0 failed
    Sleep 300
    Goto retry
  failed:
    SetErrors
  done:
FunctionEnd

Section "Sasha" Install
  Call VerifyInstallDirectory
  StrCpy $R9 "creating the installation folder"
  IfFileExists "$INSTDIR\.sasha-install" marked
    CreateDirectory "$INSTDIR"
    ClearErrors
    FileOpen $0 "$INSTDIR\.sasha-install" w
    IfErrors failed
    FileWrite $0 "Project Sasha"
    FileClose $0
    WriteRegStr HKCU "Software\ProjectSasha" "InstallDir" "$INSTDIR"
  marked:
    IfFileExists "$INSTDIR\app\Sasha.exe" clean_previous
    IfFileExists "$INSTDIR\app.previous\Sasha.exe" 0 stage
    StrCpy $R9 "recovering the previous application folder"
    ClearErrors
    Push "$INSTDIR\app.previous"
    Push "$INSTDIR\app"
    Call RenameDirectoryWithRetry
    IfErrors failed
    Goto stage
  clean_previous:
    RMDir /r "$INSTDIR\app.previous"
  stage:
    StrCpy $R9 "extracting the application files"
    RMDir /r "$INSTDIR\app.next"
    ClearErrors
    SetOutPath "$INSTDIR\app.next"
    File /r "${BUNDLE}\*"
    IfErrors failed
    IfFileExists "$INSTDIR\app.next\Sasha.exe" 0 failed
    SetOutPath "$TEMP"
    IfFileExists "$INSTDIR\app\Sasha.exe" 0 publish
      StrCpy $R9 "staging the previous application folder"
      ClearErrors
      Push "$INSTDIR\app"
      Push "$INSTDIR\app.previous"
      Call RenameDirectoryWithRetry
      IfErrors failed
  publish:
    StrCpy $R9 "activating the new application folder"
    ClearErrors
    Push "$INSTDIR\app.next"
    Push "$INSTDIR\app"
    Call RenameDirectoryWithRetry
    IfErrors rollback
    SetOutPath "$INSTDIR"
    RMDir /r "$INSTDIR\app.previous"
    Delete "$INSTDIR\.sasha-install-error"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortCut "$SMPROGRAMS\Sasha.lnk" "$INSTDIR\app\Sasha.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha" "DisplayName" "Sasha"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha" "DisplayIcon" "$INSTDIR\app\Sasha.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha" "NoModify" 1
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha" "NoRepair" 1
    Goto installed
  rollback:
    IfFileExists "$INSTDIR\app.previous\Sasha.exe" 0 failed
    Push "$INSTDIR\app.previous"
    Push "$INSTDIR\app"
    Call RenameDirectoryWithRetry
  failed:
    ClearErrors
    FileOpen $0 "$INSTDIR\.sasha-install-error" w
    IfErrors +3
    FileWrite $0 "$R9"
    FileClose $0
    SetErrorLevel 1
    Abort "Setup failed while $R9. Close applications using the install folder and try again."
  installed:
SectionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext current
  ReadRegStr $1 HKCU "Software\ProjectSasha" "InstallDir"
  StrCmp $1 $INSTDIR 0 invalid
  IfFileExists "$INSTDIR\.sasha-install" 0 invalid
  System::Call 'kernel32::OpenMutex(i 0x00100000, i 0, t "Local\ProjectSasha.Package.Running") p.r0'
  StrCmp $0 0 ready
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_ICONSTOP "Quit Sasha from its tray menu, then run uninstall again." /SD IDOK
    Abort
  invalid:
    Abort "Sasha setup could not verify the installation folder."
  ready:
FunctionEnd

Section "Uninstall"
  SetOutPath "$TEMP"
  ClearErrors
  IfFileExists "$INSTDIR\app" 0 next_runtime
  RMDir /r "$INSTDIR\app"
  IfErrors uninstall_failed
  next_runtime:
  IfFileExists "$INSTDIR\app.next" 0 previous_runtime
  RMDir /r "$INSTDIR\app.next"
  IfErrors uninstall_failed
  previous_runtime:
  IfFileExists "$INSTDIR\app.previous" 0 remove_registration
  RMDir /r "$INSTDIR\app.previous"
  IfErrors uninstall_failed
  remove_registration:
  ReadRegStr $0 HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "ProjectSasha"
  StrCmp $0 '$\"$INSTDIR\app\Sasha.exe$\" --tray' clear_startup
  StrCmp $0 "$INSTDIR\app\Sasha.exe --tray" clear_startup keep_startup
  clear_startup:
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "ProjectSasha"
  keep_startup:
    Delete "$SMPROGRAMS\Sasha.lnk"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectSasha"
    DeleteRegKey HKCU "Software\ProjectSasha"
    Delete "$INSTDIR\.sasha-install"
    Delete "$INSTDIR\.sasha-install-error"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
    Goto uninstalled
  uninstall_failed:
    SetErrorLevel 1
    Abort "Some installed files are still in use. Close Sasha and try uninstalling again."
  uninstalled:
SectionEnd
