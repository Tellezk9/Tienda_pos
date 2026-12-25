; Instalador de Windows. No editar el nombre aquí: se toma de producto.json (construir.py lo pasa).
;   makensis -DPRODUCTO="Tienda Pos" -DID=TiendaPos -DVERSION=1.0.0 -DBUILD=build instalador.nsi
Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "nsDialogs.nsh"
!include "WinMessages.nsh"
!include "Sections.nsh"

!ifndef PRODUCTO
  !define PRODUCTO "Tienda Pos"
!endif
!ifndef ID
  !define ID "TiendaPos"
!endif
!ifndef VERSION
  !define VERSION "1.0.0"
!endif
!ifndef BUILD
  !define BUILD "build"
!endif
!define REG_APP "SOFTWARE\${ID}"
!define REG_DESINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\${ID}"
; El instalador es de 32 bits: con "Sysnative" corre el PowerShell de 64 bits (si no, Windows guarda
; los datos en la parte de 32 bits del registro y el programa no los encuentra).
!define PS '"$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File'

Name "${PRODUCTO}"
!ifndef SALIDA
  !define SALIDA "."
!endif
OutFile "${SALIDA}\Instalar-${ID}-${VERSION}.exe"
Caption "Instalar ${PRODUCTO}"
RequestExecutionLevel admin
InstallDir "$PROGRAMFILES64\${PRODUCTO}"
SetCompressor /SOLID lzma
BrandingText "${PRODUCTO} ${VERSION}"
ShowInstDetails show
ShowUninstDetails show
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${PRODUCTO}"
VIAddVersionKey "FileDescription" "Instalador de ${PRODUCTO}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "${PRODUCTO}"

Var Datos
Var Revisado
Var Bloqueo
Var Actualizacion
Var InstalarVC
Var InstalarPython
Var InstalarPG
Var PuertoWeb
Var PuertoBD
Var TextoRevision
Var EmpresaLista
Var hNegocio
Var hNit
Var hCiudad
Var hTelefono
Var hLogo
Var hNombre
Var hCorreo
Var hClave
Var hClave2
Var vNegocio
Var vNit
Var vCiudad
Var vTelefono
Var vLogo
Var vNombre
Var vCorreo
Var vClave
Var vClave2
Var vUsuario
Var hPin
Var vPin
Var Modo
Var hModoPrincipal
Var hModoCaja
Var hLista
Var hUrl
Var hInicio
Var hEstado
Var CajaTotal
Var vCajaUrl
Var vCajaUrlIp
Var vCajaTienda
Var vCajaInicio

!define MUI_ICON "${BUILD}\icono.ico"
!define MUI_UNICON "${BUILD}\icono.ico"
!define MUI_ABORTWARNING
!define MUI_ABORTWARNING_TEXT "¿Seguro que quieres cancelar la instalación de ${PRODUCTO}?"
!define MUI_WELCOMEPAGE_TITLE "Bienvenido a ${PRODUCTO}"
!define MUI_WELCOMEPAGE_TEXT "Este asistente instala ${PRODUCTO} en este computador.$\r$\n$\r$\nPrimero vamos a revisar el equipo para ver qué hace falta. No se toca nada de lo que ya tengas instalado.$\r$\n$\r$\nDale Siguiente para empezar."
!define MUI_FINISHPAGE_TITLE "${PRODUCTO} quedó listo"
!define MUI_FINISHPAGE_TEXT "Para entrar, usa el ícono ${PRODUCTO} del escritorio.$\r$\n$\r$\nEn el computador principal entras con el correo y la contraseña del dueño. En una caja adicional, la primera vez entra el dueño y abre la caja que le toca; después los cajeros solo usan su PIN.$\r$\n$\r$\nLas cajas, los cajeros, los colores y el logo se manejan adentro, en Mi tienda."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Abrir ${PRODUCTO}"
!define MUI_FINISHPAGE_RUN_FUNCTION Abrir
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\LICENCIAS.txt"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Ver licencias de los componentes"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED

!insertmacro MUI_PAGE_WELCOME
Page custom PaginaModo PaginaModoSalir
Page custom PaginaRevision PaginaRevisionSalir
Page custom PaginaCaja PaginaCajaSalir
!insertmacro MUI_PAGE_INSTFILES
Page custom PaginaNegocio PaginaNegocioSalir
Page custom PaginaDueno PaginaDuenoSalir
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "Si este es el computador principal, primero se guarda una copia de tu tienda (ventas, productos, clientes, fotos) en Documentos\${PRODUCTO} - copias. Después se borra todo lo que instaló ${PRODUCTO}: el programa, su base de datos, sus servicios y accesos directos.$\r$\nLos componentes de Microsoft Visual C++ se dejan, porque otros programas los usan."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

; ---------------------------------------------------------------- inicio
Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "${PRODUCTO} necesita Windows de 64 bits."
    Abort
  ${EndIf}
  SetRegView 64
  SetShellVarContext all
  StrCpy $Datos "$APPDATA\${PRODUCTO}"
  StrCpy $Revisado 0
  StrCpy $EmpresaLista ""
  StrCpy $Modo "principal"
  ReadRegStr $0 HKLM "SOFTWARE\${ID}-Caja" "InstallDir"
  ${If} $0 != ""
    StrCpy $Modo "caja"
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------- revisión del equipo
Function PaginaRevision
  ${If} $Modo == "caja"
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Revisión del equipo" "Esto es lo que ya tienes y lo que se va a instalar."
  ${If} $Revisado == 0
    InitPluginsDir
    SetOutPath "$PLUGINSDIR\revision"
    File "${BUILD}\scripts\escanear.ps1"
    File "${BUILD}\scripts\tamanos.json"
    Banner::show /NOUNLOAD /set 76 "Revisando el equipo..." "Esto toma unos segundos."
    nsExec::Exec '${PS} "$PLUGINSDIR\revision\escanear.ps1" -Salida "$PLUGINSDIR\revision" -Producto "${PRODUCTO}" -Id "${ID}"'
    Pop $0
    Banner::destroy
    ReadINIStr $Bloqueo "$PLUGINSDIR\revision\revision.ini" "revision" "bloqueo"
    ReadINIStr $Actualizacion "$PLUGINSDIR\revision\revision.ini" "revision" "actualizacion"
    ReadINIStr $InstalarVC "$PLUGINSDIR\revision\revision.ini" "revision" "instalar_vc"
    ReadINIStr $InstalarPython "$PLUGINSDIR\revision\revision.ini" "revision" "instalar_python"
    ReadINIStr $InstalarPG "$PLUGINSDIR\revision\revision.ini" "revision" "instalar_pg"
    ReadINIStr $PuertoWeb "$PLUGINSDIR\revision\revision.ini" "revision" "puerto_web"
    ReadINIStr $PuertoBD "$PLUGINSDIR\revision\revision.ini" "revision" "puerto_bd"
    ${If} $PuertoWeb == ""
      StrCpy $Bloqueo 1
    ${EndIf}
    StrCpy $Revisado 1
  ${EndIf}

  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  nsDialogs::CreateControl EDIT ${DEFAULT_STYLES}|${WS_VSCROLL}|${ES_MULTILINE}|${ES_READONLY}|${ES_AUTOVSCROLL} ${WS_EX_CLIENTEDGE} 0 0 100% 100% ""
  Pop $TextoRevision

  ; El resumen puede ser largo: se agrega línea por línea.
  ClearErrors
  FileOpen $1 "$PLUGINSDIR\revision\revision.txt" r
  ${If} ${Errors}
    SendMessage $TextoRevision ${WM_SETTEXT} 0 "STR:No se pudo revisar el equipo. Cierra el instalador y vuelve a abrirlo como administrador."
    StrCpy $Bloqueo 1
  ${Else}
    FileSeek $1 2  ; saltar la marca BOM
    ${Do}
      ClearErrors
      FileReadUTF16LE $1 $2
      ${If} ${Errors}
        ${Break}
      ${EndIf}
      SendMessage $TextoRevision ${EM_SETSEL} -1 -1
      SendMessage $TextoRevision ${EM_REPLACESEL} 0 "STR:$2"
    ${Loop}
    FileClose $1
  ${EndIf}
  SendMessage $TextoRevision ${EM_SETSEL} 0 0

  GetDlgItem $0 $HWNDPARENT 1
  ${If} $Bloqueo == 1
    EnableWindow $0 0
  ${Else}
    ${If} $Actualizacion == 1
      SendMessage $0 ${WM_SETTEXT} 0 "STR:Actualizar"
    ${Else}
      SendMessage $0 ${WM_SETTEXT} 0 "STR:Instalar"
    ${EndIf}
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function PaginaRevisionSalir
  ${If} $Bloqueo == 1
    Abort
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------- pasos
!macro Paso NOMBRE TEXTO
  DetailPrint "${TEXTO}"
  nsExec::ExecToLog '${PS} "$INSTDIR\scripts\instalar.ps1" -Paso ${NOMBRE} -App "$INSTDIR" -Datos "$Datos" -Id "${ID}" -Producto "${PRODUCTO}" -PuertoWeb $PuertoWeb -PuertoBD $PuertoBD -Version "${VERSION}"'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_OK|MB_ICONSTOP "No se pudo completar: ${TEXTO}$\r$\n$\r$\nEl detalle quedó en $Datos\registros\instalacion.log$\r$\nPuedes volver a abrir el instalador: retoma donde quedó."
    Abort
  ${EndIf}
!macroend

Section "Principal" SecPrincipal
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  ${If} ${FileExists} "$INSTDIR\caja.txt"
    Delete "$INSTDIR\caja.txt"
    Delete "$SMSTARTUP\${PRODUCTO}.lnk"
    RMDir /r "$APPDATA\${PRODUCTO} Caja"
    DeleteRegKey HKLM "SOFTWARE\${ID}-Caja"
  ${EndIf}

  ${If} $Actualizacion == 1
    DetailPrint "Deteniendo ${PRODUCTO} para actualizar..."
    nsExec::Exec 'sc.exe stop "${ID}"'
    Pop $0
    Sleep 4000
    RMDir /r "$INSTDIR\app"
  ${EndIf}

  DetailPrint "Copiando el programa..."
  File /r "${BUILD}\app"
  File /r "${BUILD}\scripts"
  File /r "${BUILD}\componentes"
  File "${BUILD}\LICENCIAS.txt"
  File "${BUILD}\icono.ico"

  ${If} $InstalarVC == 1
    !insertmacro Paso vc "Instalando componentes de Microsoft Visual C++"
  ${EndIf}
  ${If} $InstalarPython == 1
    !insertmacro Paso python "Instalando Python propio"
  ${EndIf}
  !insertmacro Paso librerias "Instalando librerías"
  !insertmacro Paso basedatos "Preparando la base de datos propia"
  !insertmacro Paso configuracion "Escribiendo la configuración"
  ${If} $Actualizacion == 1
    !insertmacro Paso modulos "Actualizando la tienda"
  ${EndIf}
  !insertmacro Paso servicio "Iniciando el servicio ${PRODUCTO}"
  !insertmacro Paso tarea "Programando las actualizaciones automáticas"
  !insertmacro Paso registro "Registrando la instalación"
  Delete "$INSTDIR\componentes\python.tar.gz"
  RMDir /r "$INSTDIR\app\addons_tienda.anterior"
  RMDir /r "$INSTDIR\app.anterior"

  ; Accesos directos
  WriteINIStr "$INSTDIR\${PRODUCTO}.url" "InternetShortcut" "URL" "http://localhost:$PuertoWeb/odoo"
  WriteINIStr "$INSTDIR\${PRODUCTO}.url" "InternetShortcut" "IconFile" "$INSTDIR\icono.ico"
  WriteINIStr "$INSTDIR\${PRODUCTO}.url" "InternetShortcut" "IconIndex" "0"
  CreateShortCut "$DESKTOP\${PRODUCTO}.lnk" "$INSTDIR\${PRODUCTO}.url" "" "$INSTDIR\icono.ico"
  CreateDirectory "$SMPROGRAMS\${PRODUCTO}"
  CreateShortCut "$SMPROGRAMS\${PRODUCTO}\${PRODUCTO}.lnk" "$INSTDIR\${PRODUCTO}.url" "" "$INSTDIR\icono.ico"
  CreateShortCut "$SMPROGRAMS\${PRODUCTO}\Desinstalar ${PRODUCTO}.lnk" "$INSTDIR\Desinstalar.exe"

  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  WriteRegStr HKLM "${REG_DESINST}" "DisplayName" "${PRODUCTO}"
  WriteRegStr HKLM "${REG_DESINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${REG_DESINST}" "Publisher" "${PRODUCTO}"
  WriteRegStr HKLM "${REG_DESINST}" "DisplayIcon" "$INSTDIR\icono.ico"
  WriteRegStr HKLM "${REG_DESINST}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegStr HKLM "${REG_DESINST}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKLM "${REG_DESINST}" "NoModify" 1
  WriteRegDWORD HKLM "${REG_DESINST}" "NoRepair" 1
SectionEnd

; ---------------------------------------------------------------- caja adicional
Section /o "Caja" SecCaja
  SetShellVarContext all
  SetOutPath "$INSTDIR\scripts"
  File "${BUILD}\scripts\buscar_principal.ps1"
  File "${BUILD}\scripts\abrir_caja.ps1"
  SetOutPath "$INSTDIR"
  File "${BUILD}\icono.ico"
  File "${BUILD}\LICENCIAS.txt"
  FileOpen $0 "$INSTDIR\caja.txt" w
  FileWrite $0 "Caja adicional de ${PRODUCTO}. Se conecta al computador principal de la tienda."
  FileClose $0

  ; Dirección del computador principal (los cajeros pueden actualizarla: la caja la corrige sola si cambia)
  CreateDirectory "$APPDATA\${PRODUCTO} Caja"
  StrCpy $1 "$APPDATA\${PRODUCTO} Caja\caja.ini"
  FileOpen $2 $1 w
  FileWriteWord $2 0xFEFF
  FileClose $2
  WriteINIStr $1 "caja" "url" $vCajaUrl
  WriteINIStr $1 "caja" "url_ip" $vCajaUrlIp
  WriteINIStr $1 "caja" "tienda" $vCajaTienda
  nsExec::Exec 'icacls.exe "$APPDATA\${PRODUCTO} Caja" /grant *S-1-5-32-545:(OI)(CI)M'
  Pop $0
  DetailPrint "Conectada a: $vCajaTienda ($vCajaUrl)"

  CreateShortCut "$DESKTOP\${PRODUCTO}.lnk" "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "$INSTDIR\scripts\abrir_caja.ps1" -Producto "${PRODUCTO}" -Id "${ID}"' "$INSTDIR\icono.ico" 0 SW_SHOWMINIMIZED
  CreateDirectory "$SMPROGRAMS\${PRODUCTO}"
  CreateShortCut "$SMPROGRAMS\${PRODUCTO}\${PRODUCTO}.lnk" "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "$INSTDIR\scripts\abrir_caja.ps1" -Producto "${PRODUCTO}" -Id "${ID}"' "$INSTDIR\icono.ico" 0 SW_SHOWMINIMIZED
  CreateShortCut "$SMPROGRAMS\${PRODUCTO}\Desinstalar ${PRODUCTO}.lnk" "$INSTDIR\Desinstalar.exe"
  ${If} $vCajaInicio == ${BST_CHECKED}
    CreateShortCut "$SMSTARTUP\${PRODUCTO}.lnk" "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "$INSTDIR\scripts\abrir_caja.ps1" -Producto "${PRODUCTO}" -Id "${ID}"' "$INSTDIR\icono.ico" 0 SW_SHOWMINIMIZED
  ${EndIf}

  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  WriteRegStr HKLM "SOFTWARE\${ID}-Caja" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "SOFTWARE\${ID}-Caja" "Version" "${VERSION}"
  WriteRegStr HKLM "${REG_DESINST}" "DisplayName" "${PRODUCTO} (caja)"
  WriteRegStr HKLM "${REG_DESINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${REG_DESINST}" "Publisher" "${PRODUCTO}"
  WriteRegStr HKLM "${REG_DESINST}" "DisplayIcon" "$INSTDIR\icono.ico"
  WriteRegStr HKLM "${REG_DESINST}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegDWORD HKLM "${REG_DESINST}" "NoModify" 1
  WriteRegDWORD HKLM "${REG_DESINST}" "NoRepair" 1
SectionEnd

Function PaginaModo
  ; Si ya está instalado como principal, es una actualización: no se pregunta.
  ReadRegStr $0 HKLM "${REG_APP}" "InstallDir"
  ${If} $0 == ""
    ; Instalaciones hechas con la versión anterior del instalador quedaron en la parte de 32 bits
    SetRegView 32
    ReadRegStr $0 HKLM "${REG_APP}" "InstallDir"
    SetRegView 64
  ${EndIf}
  ${If} $0 != ""
    StrCpy $Modo "principal"
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "¿Qué es este computador?" "Elige cómo se va a usar ${PRODUCTO} aquí."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateRadioButton} 0 0 100% 12u "Computador principal de la tienda"
  Pop $hModoPrincipal
  ${NSD_CreateLabel} 12u 14u -12u 30u "Aquí queda toda la información de la tienda (ventas, productos, clientes). Se instala una sola vez por tienda y debe quedarse prendido mientras se vende."
  Pop $0
  ${NSD_CreateRadioButton} 0 52u 100% 12u "Caja adicional"
  Pop $hModoCaja
  ${NSD_CreateLabel} 12u 66u -12u 30u "Otro computador del local que vende conectado al principal por la red (Wi-Fi o cable). Se instala en segundos y no descarga nada."
  Pop $0
  ${If} $Modo == "caja"
    ${NSD_Check} $hModoCaja
  ${Else}
    ${NSD_Check} $hModoPrincipal
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function PaginaModoSalir
  ${NSD_GetState} $hModoCaja $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $Modo "caja"
    !insertmacro UnselectSection ${SecPrincipal}
    !insertmacro SelectSection ${SecCaja}
  ${Else}
    StrCpy $Modo "principal"
    !insertmacro SelectSection ${SecPrincipal}
    !insertmacro UnselectSection ${SecCaja}
  ${EndIf}
FunctionEnd

Function CajaBuscar
  InitPluginsDir
  SetOutPath "$PLUGINSDIR\caja"
  File "${BUILD}\scripts\buscar_principal.ps1"
  Banner::show /set 76 "Buscando el computador principal..." "Revisando la red del local. Toma unos segundos."
  nsExec::Exec '${PS} "$PLUGINSDIR\caja\buscar_principal.ps1" -Id "${ID}" -Salida "$PLUGINSDIR\caja\encontrados.ini"'
  Pop $0
  Banner::destroy
  ReadINIStr $CajaTotal "$PLUGINSDIR\caja\encontrados.ini" "encontrados" "total"
  ${If} $CajaTotal == ""
    StrCpy $CajaTotal 0
  ${EndIf}
FunctionEnd

Function CajaLlenar
  SendMessage $hLista ${CB_RESETCONTENT} 0 0
  ${If} $CajaTotal > 0
    ${NSD_SetText} $hEstado "Encontré el computador principal en la red. Si hay varias tiendas, elige la tuya:"
    EnableWindow $hLista 1
    StrCpy $3 1
    ${DoWhile} $3 <= $CajaTotal
      ReadINIStr $4 "$PLUGINSDIR\caja\encontrados.ini" "$3" "tienda"
      ReadINIStr $5 "$PLUGINSDIR\caja\encontrados.ini" "$3" "equipo"
      ${NSD_CB_AddString} $hLista "$4   (equipo $5)"
      IntOp $3 $3 + 1
    ${Loop}
    SendMessage $hLista ${CB_SETCURSEL} 0 0
    ReadINIStr $4 "$PLUGINSDIR\caja\encontrados.ini" "1" "url"
    ${NSD_SetText} $hUrl $4
  ${Else}
    ${NSD_SetText} $hEstado "No encontré el computador principal. Revisa que esté prendido y en la misma red, y dale Buscar otra vez. O escribe la dirección que sale en el principal, en Mi tienda > Conectar otra caja."
    EnableWindow $hLista 0
  ${EndIf}
FunctionEnd

Function CajaElegir
  SendMessage $hLista ${CB_GETCURSEL} 0 0 $0
  IntOp $0 $0 + 1
  ReadINIStr $1 "$PLUGINSDIR\caja\encontrados.ini" "$0" "url"
  ${NSD_SetText} $hUrl $1
FunctionEnd

Function CajaOtraVez
  Call CajaBuscar
  Call CajaLlenar
FunctionEnd

Function PaginaCaja
  ${If} $Modo != "caja"
    Abort
  ${EndIf}
  ${If} $CajaTotal == ""
    Call CajaBuscar
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Conectar con el computador principal" "La caja vende usando la información del computador principal."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 26u ""
  Pop $hEstado
  ${NSD_CreateDropList} 0 28u 100% 80u ""
  Pop $hLista
  ${NSD_OnChange} $hLista CajaElegir
  ${NSD_CreateLabel} 0 50u 100% 10u "Dirección del computador principal:"
  Pop $0
  ${NSD_CreateText} 0 62u 76% 12u "$vCajaUrl"
  Pop $hUrl
  ${NSD_CreateButton} 78% 61u 22% 14u "Buscar otra vez"
  Pop $0
  ${NSD_OnClick} $0 CajaOtraVez
  ${NSD_CreateCheckbox} 0 86u 100% 12u "Abrir la caja sola cada vez que se prende este computador"
  Pop $hInicio
  ${NSD_Check} $hInicio
  ${NSD_CreateLabel} 0 104u 100% 26u "La primera vez, el dueño entra con su correo y contraseña y abre la caja que le toca a este computador. Después los cajeros solo usan su PIN."
  Pop $0
  Call CajaLlenar
  ${If} $vCajaUrl != ""
    ${NSD_SetText} $hUrl $vCajaUrl
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function PaginaCajaSalir
  ${NSD_GetText} $hUrl $vCajaUrl
  ${NSD_GetState} $hInicio $vCajaInicio
  ${If} $vCajaUrl == ""
    MessageBox MB_OK|MB_ICONEXCLAMATION "Escribe la dirección del computador principal (sale en el principal, en Mi tienda > Conectar otra caja)."
    Abort
  ${EndIf}
  ; La dirección con número, por si el nombre del equipo no se encuentra después
  StrCpy $vCajaUrlIp ""
  ${If} $CajaTotal > 0
    SendMessage $hLista ${CB_GETCURSEL} 0 0 $0
    IntOp $0 $0 + 1
    ReadINIStr $1 "$PLUGINSDIR\caja\encontrados.ini" "$0" "url"
    ${If} $1 == $vCajaUrl
      ReadINIStr $vCajaUrlIp "$PLUGINSDIR\caja\encontrados.ini" "$0" "url_ip"
    ${EndIf}
  ${EndIf}
  Banner::show /set 76 "Probando la conexión..." "$vCajaUrl"
  nsExec::Exec '${PS} "$PLUGINSDIR\caja\buscar_principal.ps1" -Id "${ID}" -Probar "$vCajaUrl" -Salida "$PLUGINSDIR\caja\probar.ini"'
  Pop $0
  Banner::destroy
  ${If} $0 == 0
    ReadINIStr $vCajaUrl "$PLUGINSDIR\caja\probar.ini" "probar" "url"
    ReadINIStr $vCajaTienda "$PLUGINSDIR\caja\probar.ini" "probar" "tienda"
  ${ElseIf} $vCajaUrlIp != ""
    ; El nombre del equipo no respondió desde aquí: se prueba con el número
    nsExec::Exec '${PS} "$PLUGINSDIR\caja\buscar_principal.ps1" -Id "${ID}" -Probar "$vCajaUrlIp" -Salida "$PLUGINSDIR\caja\probar.ini"'
    Pop $0
    ${If} $0 == 0
      ReadINIStr $vCajaTienda "$PLUGINSDIR\caja\probar.ini" "probar" "tienda"
    ${EndIf}
  ${EndIf}
  ${If} $0 != 0
    MessageBox MB_YESNO|MB_ICONEXCLAMATION "En esa dirección no responde ${PRODUCTO}:$\r$\n$vCajaUrl$\r$\n$\r$\nRevisa que el computador principal esté prendido y que la dirección esté bien escrita.$\r$\n¿Usarla de todas formas?" IDYES usar
    Abort
    usar:
  ${EndIf}
  ${If} $vCajaUrlIp == ""
    StrCpy $vCajaUrlIp $vCajaUrl
  ${EndIf}
FunctionEnd

Function Abrir
  ${If} $Modo == "caja"
    ExecShell "open" "$DESKTOP\${PRODUCTO}.lnk"
    Return
  ${EndIf}
  ${If} $EmpresaLista == 1
    ExecShell "open" "http://localhost:$PuertoWeb/odoo"
  ${Else}
    ExecShell "open" "http://localhost:$PuertoWeb/bienvenida"
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------- datos del negocio y del dueño
; Después de instalar se crea la tienda aquí mismo, para que al finalizar ya quede funcionando.
!macro Campo ETIQUETA Y HWND VALOR
  ${NSD_CreateLabel} 0 ${Y} 34% 12u "${ETIQUETA}"
  Pop $0
  ${NSD_CreateText} 36% ${Y} 64% 12u "${VALOR}"
  Pop ${HWND}
!macroend

Function PaginaNegocio
  ${If} $Modo == "caja"
    Abort
  ${EndIf}
  ; En una actualización o un reintento solo se pregunta si la tienda todavía no existe.
  ${If} $EmpresaLista == ""
    nsExec::Exec '${PS} "$INSTDIR\scripts\crear_empresa.ps1" -Revisar -Puerto $PuertoWeb'
    Pop $0
    ${If} $0 == 3
      StrCpy $EmpresaLista 1
    ${Else}
      StrCpy $EmpresaLista 0
    ${EndIf}
  ${EndIf}
  ${If} $EmpresaLista == 1
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Tu negocio" "Estos datos salen en los recibos. Los puedes cambiar después."
  nsDialogs::Create 1018
  Pop $0
  !insertmacro Campo "Nombre del negocio *" 0 $hNegocio $vNegocio
  !insertmacro Campo "NIT (si ya lo tienes)" 20u $hNit $vNit
  !insertmacro Campo "Ciudad" 40u $hCiudad $vCiudad
  !insertmacro Campo "Teléfono" 60u $hTelefono $vTelefono
  ${NSD_CreateLabel} 0 80u 34% 12u "Logo (opcional)"
  Pop $0
  ${NSD_CreateText} 36% 80u 46% 12u "$vLogo"
  Pop $hLogo
  ${NSD_CreateButton} 84% 79u 16% 14u "Buscar..."
  Pop $0
  ${NSD_OnClick} $0 BuscarLogo
  ${NSD_CreateLabel} 0 102u 100% 30u "* Obligatorio. Si el negocio todavía no tiene NIT, déjalo vacío: se puede poner después. Si lo pones, va con su dígito de verificación (ej. 900123456-7). El logo puede ser PNG o JPG de hasta 2 MB."
  Pop $0
  ${NSD_SetFocus} $hNegocio
  nsDialogs::Show
FunctionEnd

Function BuscarLogo
  nsDialogs::SelectFileDialog open "" "Imágenes (PNG, JPG)|*.png;*.jpg;*.jpeg"
  Pop $0
  ${If} $0 != ""
    ${NSD_SetText} $hLogo $0
  ${EndIf}
FunctionEnd

Function PaginaNegocioSalir
  ${NSD_GetText} $hNegocio $vNegocio
  ${NSD_GetText} $hNit $vNit
  ${NSD_GetText} $hCiudad $vCiudad
  ${NSD_GetText} $hTelefono $vTelefono
  ${NSD_GetText} $hLogo $vLogo
  ${If} $vNegocio == ""
    MessageBox MB_OK|MB_ICONEXCLAMATION "Escribe el nombre del negocio."
    Abort
  ${EndIf}
  ${If} $vLogo != ""
  ${AndIfNot} ${FileExists} "$vLogo"
    MessageBox MB_OK|MB_ICONEXCLAMATION "No encuentro el archivo del logo. Búscalo otra vez o deja el campo vacío."
    Abort
  ${EndIf}
FunctionEnd

Function PaginaDueno
  ${If} $Modo == "caja"
  ${OrIf} $EmpresaLista == 1
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Usuario del dueño" "Con este correo y esta contraseña entras a ${PRODUCTO}."
  nsDialogs::Create 1018
  Pop $0
  !insertmacro Campo "Tu nombre *" 0 $hNombre $vNombre
  !insertmacro Campo "Correo *" 20u $hCorreo $vCorreo
  ${NSD_CreateLabel} 0 40u 34% 12u "Contraseña *"
  Pop $0
  ${NSD_CreatePassword} 36% 40u 64% 12u ""
  Pop $hClave
  ${NSD_CreateLabel} 0 60u 34% 12u "Repite la contraseña *"
  Pop $0
  ${NSD_CreatePassword} 36% 60u 64% 12u ""
  Pop $hClave2
  ${NSD_CreateLabel} 0 80u 34% 12u "PIN de la caja *"
  Pop $0
  ${NSD_CreatePassword} 36% 80u 30% 12u ""
  Pop $hPin
  ${NSD_CreateLabel} 0 98u 100% 40u "Contraseña: mínimo 8 caracteres, para entrar al programa. PIN: 4 a 6 números, para abrir la caja y vender. Los cajeros tendrán su propio PIN (se crean en Mi tienda).$\r$\nAl darle Siguiente se crea la tienda: tarda un par de minutos."
  Pop $0
  ${NSD_SetFocus} $hNombre
  nsDialogs::Show
FunctionEnd

Function PaginaDuenoSalir
  ${NSD_GetText} $hNombre $vNombre
  ${NSD_GetText} $hCorreo $vCorreo
  ${NSD_GetText} $hClave $vClave
  ${NSD_GetText} $hClave2 $vClave2
  ${NSD_GetText} $hPin $vPin
  ${If} $vNombre == ""
  ${OrIf} $vCorreo == ""
    MessageBox MB_OK|MB_ICONEXCLAMATION "Escribe tu nombre y tu correo."
    Abort
  ${EndIf}
  StrLen $0 $vClave
  ${If} $0 < 8
    MessageBox MB_OK|MB_ICONEXCLAMATION "La contraseña debe tener al menos 8 caracteres."
    Abort
  ${EndIf}
  ${If} $vClave != $vClave2
    MessageBox MB_OK|MB_ICONEXCLAMATION "Las contraseñas no coinciden."
    Abort
  ${EndIf}
  StrLen $0 $vPin
  ${If} $0 < 4
  ${OrIf} $0 > 6
    MessageBox MB_OK|MB_ICONEXCLAMATION "El PIN de la caja debe tener de 4 a 6 números."
    Abort
  ${EndIf}

  ; Datos para el script (UTF-16 para que pasen tildes y eñes). El script lo borra apenas lo lee.
  StrCpy $1 "$PLUGINSDIR\empresa.ini"
  FileOpen $2 $1 w
  FileWriteWord $2 0xFEFF
  FileClose $2
  WriteINIStr $1 "empresa" "negocio" $vNegocio
  WriteINIStr $1 "empresa" "nit" $vNit
  WriteINIStr $1 "empresa" "ciudad" $vCiudad
  WriteINIStr $1 "empresa" "telefono" $vTelefono
  WriteINIStr $1 "empresa" "logo" $vLogo
  WriteINIStr $1 "empresa" "dueno_nombre" $vNombre
  WriteINIStr $1 "empresa" "dueno_correo" $vCorreo
  WriteINIStr $1 "empresa" "dueno_clave" $vClave
  WriteINIStr $1 "empresa" "dueno_clave2" $vClave2
  WriteINIStr $1 "empresa" "dueno_pin" $vPin
  StrCpy $vClave ""
  StrCpy $vClave2 ""
  Delete "$PLUGINSDIR\resultado.ini"

  Banner::show /set 76 "Creando tu tienda..." "Esto tarda un par de minutos. No cierres esta ventana."
  nsExec::Exec '${PS} "$INSTDIR\scripts\crear_empresa.ps1" -Puerto $PuertoWeb -Ini "$1" -Resultado "$PLUGINSDIR\resultado.ini" -Log "$Datos\registros\instalacion.log"'
  Pop $0
  Banner::destroy
  Delete $1
  ReadINIStr $3 "$PLUGINSDIR\resultado.ini" "resultado" "mensaje"

  ${If} $0 == 0
  ${OrIf} $0 == 3
    StrCpy $EmpresaLista 1
    ReadINIStr $vUsuario "$PLUGINSDIR\resultado.ini" "resultado" "usuario"
    Return
  ${EndIf}
  ${If} $0 == 2
    MessageBox MB_OK|MB_ICONEXCLAMATION "Revisa estos datos:$\r$\n$\r$\n$3$\r$\n$\r$\nSi el error es del NIT o del logo, dale Atrás para corregirlo."
    Abort
  ${EndIf}
  MessageBox MB_YESNO|MB_ICONEXCLAMATION "No se pudo crear la tienda:$\r$\n$3$\r$\n$\r$\nEl detalle quedó en $Datos\registros\instalacion.log$\r$\n$\r$\n¿Quieres intentarlo otra vez? (Si dices No, el programa ya quedó instalado y la tienda se crea desde el navegador al abrirlo.)" IDNO terminar
  Abort
  terminar:
  StrCpy $EmpresaLista 0
FunctionEnd

; ---------------------------------------------------------------- desinstalar
Section "Uninstall"
  SetRegView 64
  ; Caja adicional: solo tiene accesos directos y dos scripts.
  ${If} ${FileExists} "$INSTDIR\caja.txt"
    SetShellVarContext all
    Delete "$DESKTOP\${PRODUCTO}.lnk"
    Delete "$SMSTARTUP\${PRODUCTO}.lnk"
    RMDir /r "$SMPROGRAMS\${PRODUCTO}"
    RMDir /r "$INSTDIR\scripts"
    Delete "$INSTDIR\icono.ico"
    Delete "$INSTDIR\LICENCIAS.txt"
    Delete "$INSTDIR\caja.txt"
    Delete "$INSTDIR\Desinstalar.exe"
    RMDir "$INSTDIR"
    RMDir /r "$APPDATA\${PRODUCTO} Caja"
    DeleteRegKey HKLM "${REG_DESINST}"
    DeleteRegKey HKLM "SOFTWARE\${ID}-Caja"
    Return
  ${EndIf}
  ; Seguridad: solo se desinstala si esta carpeta es de verdad una instalación de ${PRODUCTO}.
  ${IfNot} ${FileExists} "$INSTDIR\scripts\instalar.ps1"
    MessageBox MB_OK|MB_ICONSTOP "Esta carpeta no parece una instalación de ${PRODUCTO}: no se borra nada.$\r$\n$INSTDIR"
    Abort
  ${EndIf}
  ; La copia va a los Documentos de quien desinstala
  SetShellVarContext current
  StrCpy $R9 "$DOCUMENTS\${PRODUCTO} - copias"
  SetShellVarContext all
  StrCpy $Datos "$APPDATA\${PRODUCTO}"

  ; 1. Copia de seguridad (antes de tocar nada)
  DetailPrint "Guardando una copia de la tienda en $R9..."
  nsExec::ExecToLog '${PS} "$INSTDIR\scripts\desinstalar.ps1" -App "$INSTDIR" -Datos "$Datos" -Id "${ID}" -Producto "${PRODUCTO}" -Destino "$R9" -Resultado "$TEMP\${ID}-desinstalar.ini"'
  Pop $0
  ReadINIStr $R8 "$TEMP\${ID}-desinstalar.ini" "resultado" "archivo"
  ReadINIStr $R7 "$TEMP\${ID}-desinstalar.ini" "resultado" "mensaje"
  Delete "$TEMP\${ID}-desinstalar.ini"
  ${If} $0 != 0
  ${AndIf} $0 != 4
    MessageBox MB_YESNO|MB_ICONSTOP|MB_DEFBUTTON2 "No se pudo guardar la copia de la tienda:$\r$\n$R7$\r$\n$\r$\nSi sigues, se BORRAN las ventas, productos y clientes sin copia.$\r$\n¿Desinstalar de todas formas?" IDYES seguir
    ; El servicio se había detenido para la copia: se vuelve a prender y no se toca nada.
    nsExec::Exec 'sc.exe start "${ID}"'
    Pop $0
    Abort "No se desinstaló nada. El detalle quedó en $Datos\registros\instalacion.log"
  ${EndIf}
  seguir:

  ; 2. Servicios, tarea programada y regla del firewall
  DetailPrint "Deteniendo y quitando los servicios..."
  nsExec::Exec 'sc.exe stop "${ID}"'
  Pop $0
  Sleep 3000
  nsExec::Exec '"$INSTDIR\servicio\${ID}.exe" uninstall'
  Pop $0
  nsExec::Exec 'sc.exe delete "${ID}"'
  Pop $0
  nsExec::Exec 'sc.exe stop "${ID}-BaseDatos"'
  Pop $0
  Sleep 5000
  nsExec::Exec 'sc.exe delete "${ID}-BaseDatos"'
  Pop $0
  nsExec::Exec 'schtasks.exe /Delete /TN "${PRODUCTO} - actualizaciones" /F'
  Pop $0
  nsExec::Exec 'powershell.exe -NoProfile -Command "Get-NetFirewallRule -DisplayName ''${PRODUCTO}'' -ErrorAction SilentlyContinue | Remove-NetFirewallRule"'
  Pop $0

  ; 3. Accesos directos, programa, datos y registro de Windows
  DetailPrint "Borrando archivos..."
  Delete "$DESKTOP\${PRODUCTO}.lnk"
  SetShellVarContext current
  Delete "$DESKTOP\${PRODUCTO}.lnk"
  SetShellVarContext all
  RMDir /r "$SMPROGRAMS\${PRODUCTO}"
  ; Solo lo que puso el instalador. Lo que ya tenía el equipo (otro Python, otro PostgreSQL,
  ; Visual C++, otros programas) nunca se toca: Python y PostgreSQL de ${PRODUCTO} son copias propias aquí adentro.
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\app.anterior"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\pgsql"
  RMDir /r "$INSTDIR\servicio"
  RMDir /r "$INSTDIR\scripts"
  RMDir /r "$INSTDIR\componentes"
  Delete "$INSTDIR\${PRODUCTO}.url"
  Delete "$INSTDIR\icono.ico"
  Delete "$INSTDIR\LICENCIAS.txt"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  ; Datos propios de ${PRODUCTO} (ya copiados a Documentos)
  RMDir /r "$APPDATA\${PRODUCTO}"
  DeleteRegKey HKLM "${REG_DESINST}"
  DeleteRegKey HKLM "${REG_APP}"
  SetRegView 32
  DeleteRegKey HKLM "${REG_APP}"
  SetRegView 64

  ${If} $R8 != ""
    MessageBox MB_OK|MB_ICONINFORMATION "${PRODUCTO} quedó desinstalado.$\r$\n$\r$\nLa copia de la tienda quedó en:$\r$\n$R8$\r$\n$\r$\nGuárdala: con ella se recupera todo si vuelves a instalar."
  ${EndIf}
SectionEnd
