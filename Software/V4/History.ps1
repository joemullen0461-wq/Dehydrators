# Read-only history extension. Same archive root as V2, same UnitId and port.
$script:archiveSeries=$null
function Archive-Number($v){
    $n=0.0
    if($null -ne $v -and [double]::TryParse([string]$v,[Globalization.NumberStyles]::Float,[Globalization.CultureInfo]::InvariantCulture,[ref]$n) -and ![double]::IsNaN($n) -and ![double]::IsInfinity($n)){return $n}
    return $null
}
function Archive-Queue($q,$item){$q.Enqueue($item);while($q.Count -gt 500){[void]$q.Dequeue()}}
function Archive-Cutoff {
    switch($ui.HistRange.SelectedIndex){0{return [datetime]::Now.AddDays(-1)} 1{return [datetime]::Now.AddDays(-7)} 2{return [datetime]::Now.AddDays(-30)} default{return [datetime]::MinValue}}
}
function Refresh-ArchiveSafe {
    try{Refresh-Archive}catch{$ui.HistSummary.Text='History error: '+$_.Exception.Message; $script:archiveSeries=$null;Draw-ArchivePlot}
}
function Refresh-Archive {
    $cut=Archive-Cutoff;$port=$ui.PortBox.Text.Trim().ToUpperInvariant();$src=if($demoMode){'DEMO'}elseif($ui.HistSource.SelectedIndex -eq 1){$port='COM4';'SERIAL'}else{'ETHERNET'}
    $samples=New-Object 'System.Collections.Generic.Queue[object]';$events=New-Object 'System.Collections.Generic.Queue[object]'
    $files=@(Get-ChildItem -LiteralPath $root -Directory | Sort-Object Name | ForEach-Object {Join-Path $_.FullName 'telemetry.csv'} | Where-Object {Test-Path -LiteralPath $_})
    $metric=@('Pressure','Temperature','DutyPercent','CompressorHours')[$ui.HistMetric.SelectedIndex];$count=0;$first=$null;$last=$null;$lastHours=$null;$firstHours=$null;$hoursDrop=$false;$oldHours=$null
    $buckets=@{};$summaries=@{};$step=if($cut -eq [datetime]::MinValue){$oldest=[datetime]::Now;foreach($f in $files){$name=Split-Path (Split-Path $f -Parent) -Leaf;$dt=[datetime]::MinValue;if($name.Length -ge 15 -and [datetime]::TryParseExact($name.Substring(0,15),'yyyyMMdd_HHmmss',[Globalization.CultureInfo]::InvariantCulture,[Globalization.DateTimeStyles]::None,[ref]$dt) -and $dt -lt $oldest){$oldest=$dt}};[math]::Max(60,([datetime]::Now-$oldest).TotalSeconds/300)}else{[math]::Max(60,([datetime]::Now-$cut).TotalSeconds/300)}
    foreach($file in $files){
        $prev=$null;$prevTime=$null
        Import-Csv -LiteralPath $file | ForEach-Object {
            $r=$_;$t=[datetime]::MinValue
            if($r.Source -eq $src -and $r.Port -eq $port -and [datetime]::TryParse($r.Timestamp,[ref]$t) -and $t -ge $cut -and $t -le [datetime]::Now){
                $count++;if(!$first -or $t -lt $first){$first=$t};if(!$last -or $t -gt $last){$last=$t}
                Archive-Queue $samples $r
                $status="$($r.Can1State)/$($r.Can1Condition) | $($r.Can2State)/$($r.Can2Condition) | $($r.Alarm)"
                $gap=(!$prevTime -or ($t-$prevTime).TotalSeconds -gt 20 -or $t -lt $prevTime)
                if($gap -or $status -ne $prev){Archive-Queue $events ([pscustomobject]@{Timestamp=$r.Timestamp;Type=$(if($gap){'Observation start / gap'}else{'Observed change'});Canister1="$($r.Can1State) / $($r.Can1Condition)";Canister2="$($r.Can2State) / $($r.Can2Condition)";Alarm=$r.Alarm})}
                $prev=$status;$prevTime=$t
                $h=Archive-Number $r.CompressorHours;if($null -ne $h){if($null -eq $firstHours){$firstHours=$h};if($null -ne $oldHours -and $h -lt $oldHours){$hoursDrop=$true};$oldHours=$h;$lastHours=$h}
                $v=Archive-Number $r.$metric
                if($null -ne $v){
                    $u=switch($metric){'Pressure'{if($r.PressureUnit){$r.PressureUnit.ToLowerInvariant()}else{'unlabelled'}} 'Temperature'{$r.TemperatureUnit} 'DutyPercent'{'%'} 'CompressorHours'{'h'}}
                    if($u -and ($metric -ne 'Temperature' -or $u -eq 'C')){
                        $key=[string]$u;if(!$summaries.ContainsKey($key)){$summaries[$key]=@{Count=0;Min=$v;Max=$v;Sum=0.0;Last=$t}}
                        $z=$summaries[$key];$z.Count++;$z.Min=[math]::Min($z.Min,$v);$z.Max=[math]::Max($z.Max,$v);$z.Sum+=$v;if($t -gt $z.Last){$z.Last=$t}
                        $seconds=($t-[datetime]'1970-01-01').TotalSeconds;$bin=[math]::Floor($seconds/$step);$bk="$key|$bin"
                        if(!$buckets.ContainsKey($bk)){$buckets[$bk]=@{Unit=$key;Time=([datetime]'1970-01-01').AddSeconds($bin*$step+$step/2);Min=$v;Max=$v;Sum=0.0;Count=0}}
                        $b=$buckets[$bk];$b.Min=[math]::Min($b.Min,$v);$b.Max=[math]::Max($b.Max,$v);$b.Sum+=$v;$b.Count++
                    }
                }
            }
        }
    }
    $ui.HistSamples.ItemsSource=@($samples.ToArray() | Sort-Object Timestamp -Descending)
    $ui.HistEvents.ItemsSource=@($events.ToArray() | Sort-Object Timestamp -Descending)
    Read-Cycles
    $archiveCycles=@();if(Test-Path -LiteralPath $cyclePath){$archiveCycles=@(Import-Csv -LiteralPath $cyclePath | Where-Object {$_.Port -eq $port})};$filtered=@($archiveCycles | Where-Object {try{[datetime]$_.End -ge $cut}catch{$false}} | Sort-Object End -Descending)
    $ui.HistCycles.ItemsSource=$filtered
    $ui.HistCycleSummary.Text=(@(foreach($id in 1,2){$r=@($filtered|Where-Object {$_.Canister -eq "$id" -and $_.State -eq 'REGENERATING' -and $_.Complete -eq 'True' -and $_.Outcome -eq 'READY'});$svc=@($filtered|Where-Object {$_.Canister -eq "$id" -and $_.State -eq 'IN USE' -and $_.Complete -eq 'True'});"CAN ${id}: $($r.Count) fully witnessed successful regenerations; $($svc.Count) full service intervals"}) -join ' | ')
    $ui.HistSummary.Text="$count archived samples | $src | $port | UnitId $UnitId"+$(if($first){" | $($first.ToString('g')) to $($last.ToString('g'))"}else{' | No data in selected range'})
    $hourText=if($null -eq $lastHours){'Controller lifetime hours: not reported in these samples'}else{"First / latest reported compressor hours: $firstHours / $lastHours"+$(if($hoursDrop){' | Counter decrease observed; no delta calculated'}else{" | Counter delta: $(Show-Number ($lastHours-$firstHours)) h"})}
    $script:archiveSeries=$null;$ui.HistStats.Text=$hourText
    if($summaries.Count){$chosen=@($summaries.Keys | Sort-Object {$summaries[$_].Last} -Descending)[0];$z=$summaries[$chosen];$data=@($buckets.Values | Where-Object {$_.Unit -eq $chosen} | Sort-Object Time);$script:archiveSeries=@{Data=$data;Min=$z.Min;Max=$z.Max;Start=$(if($first -lt $data[0].Time){$first}else{$data[0].Time});End=$(if($last -gt $data[-1].Time){$last}else{$data[-1].Time});Unit=$chosen};$ui.HistStats.Text+="`n$metric ($chosen) | min $(Show-Number $z.Min) | mean $(Show-Number ($z.Sum/$z.Count)) | max $(Show-Number $z.Max) | $($z.Count) readings. Bars show min/max per time bucket; dot is mean."+$(if($summaries.Count -gt 1){' Other units excluded from chart; see CSV.'}else{''})}
    Draw-ArchivePlot
}
function Draw-ArchivePlot {
    $c=$ui.HistPlot;$c.Children.Clear();$w=$c.ActualWidth;$h=$c.ActualHeight;if($w -lt 120 -or $h -lt 50){return}
    if(!$archiveSeries){Add-PlotText $c 'No decoded readings for this metric / range.' 10 25;return}
    $a=$archiveSeries;$lo=[double]$a.Min;$hi=[double]$a.Max;if($hi -eq $lo){$p=[math]::Max(0.05,[math]::Abs($lo)*0.02);$lo-=$p;$hi+=$p}
    $l=60;$r=$w-12;$top=10;$bot=$h-25;$span=[math]::Max(1,($a.End-$a.Start).TotalSeconds)
    for($i=0;$i -le 4;$i++){$y=$top+($bot-$top)*$i/4;Draw-Line $c $l $y $r $y '#30343E';Add-PlotText $c (Show-Number ($hi-($hi-$lo)*$i/4)) 0 ($y-6)}
    foreach($b in $a.Data){$x=$l+($r-$l)*($b.Time-$a.Start).TotalSeconds/$span;$y1=$bot-($bot-$top)*($b.Max-$lo)/($hi-$lo);$y2=$bot-($bot-$top)*($b.Min-$lo)/($hi-$lo);Draw-Line $c $x $y1 $x ([math]::Max($y1+1,$y2)) '#72A9FF' 2;$ym=$bot-($bot-$top)*($b.Sum/$b.Count-$lo)/($hi-$lo);Draw-Line $c ($x-2) $ym ($x+2) $ym '#F7B65B' 2}
    Add-PlotText $c ($a.Start.ToString('MM-dd HH:mm')) $l ($h-17);Add-PlotText $c ($a.End.ToString('MM-dd HH:mm')) ([math]::Max($l,$r-85)) ($h-17)
}
function Refresh-UnitArchive {
    try{$path=Join-Path $root 'controller-snapshots.csv';$ui.UnitSnapshots.ItemsSource=@();if(!$demoMode -and (Test-Path -LiteralPath $path)){$ui.UnitSnapshots.ItemsSource=@(Import-Csv -LiteralPath $path | Sort-Object Timestamp -Descending)}}catch{$ui.UnitResult.Text='Snapshot archive error: '+$_.Exception.Message}
}
function Read-UnitSnapshot {
    if($demoMode){$ui.UnitResult.Text='Disabled in demo mode.';return}
    $ip=$null;if(![Net.IPAddress]::TryParse($ui.UnitIP.Text.Trim(),[ref]$ip) -or $ip.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork){$ui.UnitResult.Text='Enter the verified IPv4 address of this dehydrator.';return}
    if($ip.Equals([Net.IPAddress]::Any) -or $ip.Equals([Net.IPAddress]::Broadcast) -or ($ip.GetAddressBytes())[0] -ge 224){$ui.UnitResult.Text='Enter a unicast IPv4 address.';return}
    # ETI manual pp. 58-61: C,index,command; Y/N/?,index,command,data. No control commands.
    $udp=$null;$rows=@();$good=0;$index=0;$path=Join-Path $root 'controller-snapshots.csv'
    try{
        $udp=[Net.Sockets.UdpClient]::new();$udp.Connect($ip,52091);$udp.Client.ReceiveTimeout=650
        foreach($cmd in 'T','I','C','M','R'){
            $index++;$q=[byte[]]@(0x43,$index,[byte][char]$cmd);$payload='';$result='';$meaning=''
            try{[void]$udp.Send($q,$q.Length);$remote=[Net.IPEndPoint]::new([Net.IPAddress]::Any,0);$reply=$udp.Receive([ref]$remote)
                if($reply.Length -lt 3 -or $reply[1] -ne $index -or $reply[2] -ne $q[2]){throw 'Unmatched reply'}
                $result=[string][char]$reply[0];$payload=[Text.Encoding]::ASCII.GetString($reply,3,$reply.Length-3);if($result -eq 'Y'){$good++;$meaning=switch($cmd){'T'{if($payload -match '^\d+(\.\d+)?$'){"Accumulated compressor hours: $payload"}else{'Unexpected hours format'}} 'I'{"Firmware / serial: $payload"} 'C'{"Pressure configuration (raw): $payload"} 'M'{"Metric status (raw): $payload"} 'R'{"Active alarm codes (raw): $payload"}}}else{$meaning='Rejected or unsupported'}
            }catch{$result='ERROR';$meaning=$_.Exception.Message}
            $rows+=[pscustomobject][ordered]@{Timestamp=(Get-Date).ToString('o');IP=$ip.ToString();Command=$cmd;Result=$result;Data=$payload;Meaning=$meaning}
        }
        $rows | Export-Csv -LiteralPath $path -Append -NoTypeInformation -Encoding UTF8
        $ui.UnitResult.Text="$good / 5 controller queries accepted. Snapshots saved with collection time, not historical event timestamps. Verify the returned serial number matches the physical unit."
    }catch{$ui.UnitResult.Text='Controller query error: '+$_.Exception.Message}finally{if($udp){$udp.Dispose()}}
    Refresh-UnitArchive
}
