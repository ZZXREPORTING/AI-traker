# Compile the optional offline OCR helper using the Windows .NET Framework.
$ErrorActionPreference = 'Stop'
$compiler = "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$metadata = "$env:windir\System32\WinMetadata"
$gac = "$env:windir\Microsoft.NET\assembly\GAC_MSIL"
$refs = foreach ($name in 'System.Runtime','System.Runtime.WindowsRuntime') {
    $file = Get-ChildItem -LiteralPath "$gac\$name" -Recurse -Filter "$name.dll" | Select-Object -First 1
    if (!$file) { throw "Missing framework assembly $name" }
    "/reference:$($file.FullName)"
}
$refs += foreach ($name in 'Foundation','Globalization','Media','Graphics','Storage') {
    "/reference:$metadata\Windows.$name.winmd"
}
& $compiler /nologo "/out:$PSScriptRoot\LocalOcr.exe" @refs "$PSScriptRoot\LocalOcr.cs"
if ($LASTEXITCODE -ne 0) { throw 'Could not compile LocalOcr.cs' }
