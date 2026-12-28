# Conta, uma linha JSON por vez, o que o Spotify deste computador toca. Quem informa e o proprio Windows (o mesmo aviso do controle de volume):
# nada de senha, nem de conversa com o Spotify. Chamado por servidor/spotify.py. Precisa do Windows PowerShell 5.1.
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$tarefa = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Esperar($pedido, $tipo) { $t = $tarefa.MakeGenericMethod($tipo).Invoke($null, @($pedido)); if (-not $t.Wait(5000)) { throw 'o Windows demorou' }; $t.Result }
$tipoGerente = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$tipoMusica = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
$gerente = Esperar ($tipoGerente::RequestAsync()) $tipoGerente
$pai = if ($args) { Get-Process -Id $args[0] }           # sem isto, este programa ficaria rodando sozinho depois do ajudante
$antes = ''; $falou = [DateTime]::MinValue
while (-not $pai -or -not $pai.HasExited) {
  $d = @{ tocando = $false; titulo = '' }; $marca = ''
  try {
    $sessao = $gerente.GetSessions() | Where-Object { $_.SourceAppUserModelId -like '*Spotify*' } | Select-Object -First 1
    if ($sessao) {
      $m = Esperar ($sessao.TryGetMediaPropertiesAsync()) $tipoMusica
      $tempo = $sessao.GetTimelineProperties(); $tocando = "$($sessao.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing'
      $posicao = $tempo.Position.TotalSeconds
      if ($tocando) { $posicao += ([DateTimeOffset]::UtcNow - $tempo.LastUpdatedTime).TotalSeconds }
      $d = @{ tocando = $tocando; titulo = "$($m.Title)"; artista = "$($m.Artist)"; disco = "$($m.AlbumTitle)"; duracao = $tempo.EndTime.TotalSeconds; posicao = $posicao }
      $marca = "$($tempo.LastUpdatedTime.UtcTicks)|$tocando|$($m.Title)|$($m.Artist)"
    }
  } catch { }            # o Spotify fechou no meio da pergunta: conta como parado, e a proxima volta acerta
  if ($marca -ne $antes -or ([DateTime]::UtcNow - $falou).TotalSeconds -ge 5) {
    $antes = $marca; $falou = [DateTime]::UtcNow
    try { [Console]::Out.WriteLine((ConvertTo-Json $d -Compress)); [Console]::Out.Flush() } catch { exit }     # quem chamou ja saiu
  }
  Start-Sleep -Milliseconds 400
}
