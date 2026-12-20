$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if(Test-Path -LiteralPath 'tools'){throw 'Use an empty checkout or keep the existing tools folder.'}
$temp = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $temp | Out-Null
$zip = Join-Path $temp 'runtime.zip'
Invoke-WebRequest -Uri 'https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-1.2.0-Windows-x64.zip' -OutFile $zip
if((Get-FileHash -LiteralPath $zip).Hash -ne '22f018c5ecda9d73dcbb69f1041f2f2ed05cb14163c072c1bfdc8afd167e943f'){throw 'Invalid JetVideo runtime SHA-256'}
tar.exe -xf $zip -C $temp tools
if ($LASTEXITCODE) { throw 'Cannot extract runtime' }
Copy-Item -LiteralPath (Join-Path $temp 'tools') -Destination 'tools' -Recurse
Copy-Item -Path 'build_tools/PROVENANCE-*.txt' -Destination 'tools/whisper'

Copy-Item -LiteralPath 'loops' -Destination 'tools/balls' -Recurse
