# Track only continuously witnessed transitions. Never extrapolate across outages.
function Reset-Observation {
    $script:track=@{}
    foreach($id in 1,2){$script:track[$id]=@{State='UNKNOWN';Start=$null;Last=$null;Complete=$false}}
}
function Duration-Text($hours){
    if($null -eq $hours){return '--'}
    $mins=[int][math]::Floor([math]::Max(0,[double]$hours)*60)
    return ('{0}h {1:00}m' -f [math]::Floor($mins/60),($mins%60))
}
function Read-Cycles {
    $script:cycles=@()
    if(Test-Path -LiteralPath $cyclePath){$script:cycles=@(Import-Csv -LiteralPath $cyclePath | Where-Object {$_.Port -eq $ui.PortBox.Text.Trim().ToUpperInvariant()})}
}
function Cycle-Hours($id,$state){
    return @($cycles | Where-Object { $_.Canister -eq [string]$id -and $_.State -eq $state -and $_.Complete -eq 'True' -and ($state -ne 'REGENERATING' -or $_.Outcome -eq 'READY') } | ForEach-Object {[double]::Parse($_.Hours,[Globalization.CultureInfo]::InvariantCulture)})
}
function Observe-Can($id,$d,$now){
    $r=$track[$id];$new=$d.State
    if($new -eq 'UNKNOWN' -or ($r.Last -and ($now-$r.Last).TotalSeconds -gt 20)){$r.State='UNKNOWN';$r.Start=$null;$r.Complete=$false}
    if($new -ne $r.State){
        if($r.Start -and $r.Last -and $new -ne 'UNKNOWN' -and $r.State -in @('IN USE','REGENERATING')){
            $hours=($now-$r.Start).TotalHours
            $outcome=if($d.Condition -eq 'FAILED'){'FAILED'}elseif($r.State -eq 'REGENERATING' -and $d.Condition -eq 'DRY' -and $new -in @('IDLE','IN USE')){'READY'}else{'UNCONFIRMED'}
            $record=[pscustomobject][ordered]@{Port=$ui.PortBox.Text.Trim().ToUpperInvariant();Canister=$id;State=$r.State;Start=$r.Start.ToString('o');End=$now.ToString('o');Hours=$hours.ToString('0.000000',[Globalization.CultureInfo]::InvariantCulture);Complete=$r.Complete;Outcome=$outcome;EndState=$new;EndCondition=$d.Condition}
            $record | Export-Csv -LiteralPath $cyclePath -Append -NoTypeInformation -Encoding UTF8
            $script:cycles+= $record
            Add-Event "Can $id $($r.State) ended: $(Duration-Text $hours), complete observation=$($r.Complete), $outcome"
        }
        $r.Complete=($r.State -ne 'UNKNOWN' -and $new -ne 'UNKNOWN');$r.Start=$now;$r.State=$new
    }
    $r.Last=$now
}
function Show-Cycles($d,$now){
    foreach($id in 1,2){
        $c=$d["Can$id"];Observe-Can $id $c $now;$r=$track[$id]
        $h=if($r.Start -and $r.State -ne 'UNKNOWN'){($now-$r.Start).TotalHours}else{$null}
        $reg=@(Cycle-Hours $id 'REGENERATING');$svc=@(Cycle-Hours $id 'IN USE')
        $base=if($reg.Count){($reg | Measure-Object -Maximum).Maximum}else{8.0}
        $label=if($r.Complete){'Elapsed'}else{'Observed at least'}
        $ui["Can${id}Timing"].Text=if($null -eq $h){'Timing unavailable'}else{"${label}: $(Duration-Text $h)"}
        $ui["Can${id}Estimate"].Text=switch($c.State){
            'REGENERATING' {if(!$r.Complete){'Started before observation; ETA unknown'}elseif($h -ge $base){'Beyond estimated duration; awaiting READY'}else{"Estimated remaining: $(Duration-Text ($base-$h))"}}
            'IDLE' {switch($c.Condition){'DRY'{'READY / standby - no scheduled regeneration known'} 'WET'{'WET - regeneration required; start time unknown'} 'FAILED'{'FAILED - not ready'} default{'Standby readiness unknown'}}}
            'IN USE' {if($svc.Count -and $r.Complete){"Observed interval estimate left: $(Duration-Text ([math]::Max(0,($svc | Measure-Object -Minimum).Minimum-$h)))"}else{'Next regeneration time unknown'}}
            default {'Awaiting decoded state'}
        }
        $lastReg=if($reg.Count){Duration-Text $reg[-1]}else{'--'};$lastSvc=if($svc.Count){Duration-Text $svc[-1]}else{'--'}
        $avg=if($svc.Count){Duration-Text ($svc | Measure-Object -Average).Average}else{'--'}
        $fail=@($cycles | Where-Object {$_.Canister -eq [string]$id -and $_.State -eq 'REGENERATING' -and $_.Outcome -eq 'FAILED'}).Count
        $ui["Can${id}Stats"].Text="Last regen: $lastReg | Last service: $lastSvc`nAverage service: $avg | Complete ready cycles: $($reg.Count) | Observed failures: $fail"
    }
    $ui.MarginValue.Text='NOT ESTABLISHED';$ui.MarginValue.Foreground=Brush '#929BAA';$ui.MarginDetail.Text='Need continuously observed service and regeneration cycles for both canisters. No numerical dew-point forecast available.'
    $active=@(1,2 | Where-Object {$d["Can$_"].State -eq 'IN USE'});$regen=@(1,2 | Where-Object {$d["Can$_"].State -eq 'REGENERATING'})
    if($active.Count -eq 1 -and $regen.Count -eq 1){
        $a=$active[0];$b=$regen[0];$ar=$track[$a];$br=$track[$b];$svc=@(Cycle-Hours $a 'IN USE');$reg=@(Cycle-Hours $b 'REGENERATING')
        if($svc.Count -and $reg.Count -and $ar.Complete -and $br.Complete){
            $available=($svc | Measure-Object -Minimum).Minimum-($now-$ar.Start).TotalHours
            $needed=($reg | Measure-Object -Maximum).Maximum-($now-$br.Start).TotalHours
            if($needed -le 0){$ui.MarginValue.Text='REGEN OVER ESTIMATE';$ui.MarginValue.Foreground=Brush '#F7B65B';$ui.MarginDetail.Text='Regenerating canister has not yet reported ready.'}
            else{$margin=$available-$needed;$sign=if($margin -lt 0){'-'}else{'+'};$ui.MarginValue.Text=$sign+(Duration-Text ([math]::Abs($margin)));$ui.MarginValue.Foreground=Brush $(if($margin -le 0){'#FA7979'}else{'#4CD3A0'});$ui.MarginDetail.Text="Historical estimate only (forced changes can bias it): CAN $a shortest service versus CAN $b longest successful regeneration. Samples: $($svc.Count)/$($reg.Count)."}
        }
    }elseif($active.Count -eq 1){$b=3-$active[0];if($d["Can$b"].State -eq 'IDLE' -and $d["Can$b"].Condition -eq 'DRY'){$ui.MarginValue.Text='STANDBY READY';$ui.MarginValue.Foreground=Brush '#4CD3A0';$ui.MarginDetail.Text="CAN $b reports ready and idle. Capacity still requires observed cycles."}}
    if($d.Can1.Condition -eq 'FAILED' -or $d.Can2.Condition -eq 'FAILED'){$ui.MarginValue.Text='CANISTER FAILURE';$ui.MarginValue.Foreground=Brush '#FA7979';$ui.MarginDetail.Text='Controller reports a failed/dead canister.'}
}
