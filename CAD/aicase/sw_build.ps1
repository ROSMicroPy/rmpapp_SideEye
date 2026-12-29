param([ValidateSet('Build','Validate')][string]$Mode='Validate')
$ErrorActionPreference='Stop'
$api='C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist'
Add-Type -Path "$api\SolidWorks.Interop.sldworks.dll"
Add-Type -Path "$api\SolidWorks.Interop.swconst.dll"
Add-Type -Path "$PSScriptRoot\sw_build.cs" -ReferencedAssemblies "$api\SolidWorks.Interop.sldworks.dll","$api\SolidWorks.Interop.swconst.dll"
[NativeCaseBuilder]::Run($PSScriptRoot,$Mode)
