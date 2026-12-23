; Build with build_windows_internal.py. The file lists come from the same
; staging tree for the install and uninstall code paths.
Unicode true
RequestExecutionLevel user
ManifestSupportedOS all
ManifestDPIAware true
AllowSkipFiles off
CRCCheck on
SetCompressor /SOLID lzma
SetCompressorDictSize 32

!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!define APP "xFRAME808"
!define DISPLAY "xFRAME808 (x64)"
; Keep the per-user installation identity so the 3.6.1 build upgrades in place.
!define PREVIOUS_DISPLAY "xFRAME808 內部版"
!define ROOT "$LOCALAPPDATA\Programs\xFRAME808-Internal"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\xFRAME808-Internal"
!define REMOVE "Uninstall-xFRAME808.exe"

Name "${DISPLAY}"
OutFile "xFRAME808-Windows.exe"
InstallDir "${ROOT}"
BrandingText "xFRAME808  •  ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1028 "ProductName" "${DISPLAY}"
VIAddVersionKey /LANG=1028 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1028 "FileDescription" "xFRAME808 安裝程式"
VIAddVersionKey /LANG=1028 "FileVersion" "${VERSION}.0"
VIAddVersionKey /LANG=1028 "LegalCopyright" "Copyright 2026 sywanjeng"
VIAddVersionKey /LANG=1028 "CompanyName" "0xlab"

!define MUI_ICON "xframe.ico"
!define MUI_UNICON "xframe.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "安裝 xFRAME808 ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "批次為商品圖片及短片套框。$\r$\n$\r$\n本程式只會安裝在目前的 Windows 使用者帳號中，不需系統管理員權限。$\r$\n$\r$\n更新前請先關閉 xFRAME808。"
!insertmacro MUI_PAGE_WELCOME
!define MUI_COMPONENTSPAGE_NODESC
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\xFRAME808.exe"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!define MUI_FINISHPAGE_RUN_TEXT "啟動 xFRAME808"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "TradChinese"

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
  ${OrIfNot} ${AtLeastBuild} 17763
    MessageBox MB_OK|MB_ICONSTOP "需要可執行 x64 程式的 Windows 10 1809 或更新版本。" /SD IDOK
    Abort
  ${EndIf}
  SetShellVarContext current
  SetRegView 64
  StrCpy $INSTDIR "${ROOT}"
FunctionEnd

Function un.onInit
  SetShellVarContext current
  SetRegView 64
  ReadRegStr $0 HKCU "${REGKEY}" "InstallLocation"
  ${If} $0 != "${ROOT}"
    MessageBox MB_OK|MB_ICONSTOP "找不到這個帳號的 xFRAME808 安裝記錄。" /SD IDOK
    Abort
  ${EndIf}
  StrCpy $INSTDIR "${ROOT}"
FunctionEnd

!macro CheckClosed
  ${If} ${FileExists} "$INSTDIR\xFRAME808.exe"
    ClearErrors
    FileOpen $0 "$INSTDIR\xFRAME808.exe" a
    ${If} ${Errors}
      MessageBox MB_OK|MB_ICONSTOP "無法更新程式檔案。請關閉 xFRAME808 後再試一次。" /SD IDOK
      SetErrorLevel 2
      Abort
    ${EndIf}
    FileClose $0
  ${EndIf}
!macroend

Section "xFRAME808 主程式與開始功能表捷徑" SEC_MAIN
  SectionIn RO
  !insertmacro CheckClosed
  SetOverwrite on
  !include "install.nsh"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\${REMOVE}"
  ReadRegStr $0 HKCU "${REGKEY}" "DisplayName"
  ${If} $0 == "${PREVIOUS_DISPLAY}"
    Delete "$SMPROGRAMS\${PREVIOUS_DISPLAY}.lnk"
    Delete "$DESKTOP\${PREVIOUS_DISPLAY}.lnk"
  ${EndIf}
  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${DISPLAY}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "0xlab"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\xFRAME808.exe"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\${REMOVE}"'
  WriteRegStr HKCU "${REGKEY}" "QuietUninstallString" '"$INSTDIR\${REMOVE}" /S'
  WriteRegDWORD HKCU "${REGKEY}" "EstimatedSize" ${PAYLOAD_KIB}
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
  CreateShortCut "$SMPROGRAMS\${DISPLAY}.lnk" "$INSTDIR\xFRAME808.exe"
SectionEnd

Section "建立桌面捷徑" SEC_DESKTOP
  CreateShortCut "$DESKTOP\${DISPLAY}.lnk" "$INSTDIR\xFRAME808.exe"
SectionEnd

Section "Uninstall"
  !insertmacro CheckClosed
  SetOutPath "$TEMP"
  Delete "$SMPROGRAMS\${DISPLAY}.lnk"
  Delete "$DESKTOP\${DISPLAY}.lnk"
  !include "remove.nsh"
  Delete "$INSTDIR\${REMOVE}"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${REGKEY}"
SectionEnd
