# Voces de Windows para server/voz.py. Queda abierto (cargar las voces tarda medio segundo):
# lee una linea JSON en base64 por pedido y contesta una linea con el WAV en base64, o "ERROR ...".
# Se cierra solo cuando la app se cierra (la entrada queda vacia). ASCII a proposito: PowerShell
# 5.1 lee los .ps1 sin BOM con la codificacion de la maquina.
$ErrorActionPreference = 'Stop'
[void][Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
[void][Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime]
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Op($op, $tipo) {
    $t = $asTask.MakeGenericMethod($tipo).Invoke($null, @($op))
    if (-not $t.Wait(10000)) { throw 'tiempo agotado' }
    $t.Result
}
$voces = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices
$s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
while ($null -ne ($linea = [Console]::In.ReadLine())) {
    try {
        $p = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($linea)) | ConvertFrom-Json
        $deIdioma = @($voces | Where-Object { $_.Language -eq $p.lang })
        if (-not $deIdioma) { $deIdioma = @($voces | Where-Object { $_.Language.Split('-')[0] -eq $p.lang.Split('-')[0] }) }
        if (-not $deIdioma) { throw 'sin voz en ese idioma' }
        $v = $deIdioma | Where-Object { "$($_.Gender)" -eq $p.genero } | Select-Object -First 1
        if (-not $v) { $v = $deIdioma[0] }
        $s.Voice = $v
        $s.Options.SpeakingRate = [double]$p.ritmo
        $s.Options.AudioPitch = [double]$p.tono
        $st = Wait-Op ($s.SynthesizeTextToStreamAsync($p.texto)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
        $n = [uint32]$st.Size
        $r = New-Object Windows.Storage.Streams.DataReader($st.GetInputStreamAt(0))
        [void](Wait-Op ($r.LoadAsync($n)) ([uint32]))
        $b = New-Object byte[] $n
        $r.ReadBytes($b)
        [Console]::Out.WriteLine([Convert]::ToBase64String($b))
    } catch {
        [Console]::Out.WriteLine('ERROR ' + ($_.Exception.Message -replace '\s+', ' '))
    }
    [Console]::Out.Flush()
}
