# Reads what Spotify is playing from Windows' own media controls and prints it as JSON, four times a second.
# A number written to its input jumps to that second of the song.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$propType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Op($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait() | Out-Null; $t.Result }
$mgr = Wait-Op ($mgrType::RequestAsync()) $mgrType
$last = $null; $send = 0; $sent = $null
$stdin = New-Object IO.StreamReader([Console]::OpenStandardInput())
$read = $stdin.ReadLineAsync()
# PowerShell 5.1 can't pick this overload for a WinRT object by itself
$input_ = [Windows.Storage.Streams.IInputStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$asStream = [System.IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead', [Type[]]@($input_))
while ($true) {
  $out = @{}
  try {
    $s = $mgr.GetSessions() | Where-Object { $_.SourceAppUserModelId -like '*Spotify*' } | Select-Object -First 1
    if ($s) {
      $m = Wait-Op ($s.TryGetMediaPropertiesAsync()) $propType
      $art = $null
      # the cover can lag behind the title, so keep checking for a while and send it when it changes
      $key = "$($m.Title)|$($m.Artist)|$($m.AlbumTitle)"
      if ($key -ne $last) { $last = $key; $send = 24 }
      if ($send -gt 0 -and $m.Thumbnail) {
        $send--
        $stream = Wait-Op ($m.Thumbnail.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime])
        $bytes = New-Object IO.MemoryStream
        $asStream.Invoke($null, @($stream)).CopyTo($bytes)
        $read_ = [Convert]::ToBase64String($bytes.ToArray())
        if ($read_ -ne $sent) { $sent = $read_; $art = $read_ }
      }
      $t = $s.GetTimelineProperties()
      $playing = "$($s.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing'
      $pos = $t.Position.TotalSeconds
      if ($playing) { $pos += ([DateTimeOffset]::Now - $t.LastUpdatedTime).TotalSeconds }
      $out = @{ title = $m.Title; artist = $m.Artist; album = $m.AlbumTitle; duration = $t.EndTime.TotalSeconds; position = $pos; playing = $playing }
      if ($art) { $out.art = $art }
    }
  } catch {}
  [Console]::WriteLine((ConvertTo-Json $out -Compress))
  if ($read.Wait(250)) {
    if ($null -eq $read.Result) { break }
    try {
      $ticks = [long]([double]::Parse($read.Result, [Globalization.CultureInfo]::InvariantCulture) * 1e7)
      if ($s) { $null = Wait-Op ($s.TryChangePlaybackPositionAsync($ticks)) ([bool]) }
    } catch {}
    $read = $stdin.ReadLineAsync()
  }
}
