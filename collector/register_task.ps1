# KOL 그룹방 수집을 윈도우 작업 스케줄러에 등록한다. (한 번만 실행)
#   powershell -NoProfile -ExecutionPolicy Bypass -File collector\register_task.ps1
# 매일 00:20 에 돌고, 그 시간에 PC가 꺼져 있었으면 다음에 켜서 로그인했을 때 바로 돈다.
# 지우려면: Unregister-ScheduledTask -TaskName 'KOL 그룹방 수집' -Confirm:$false
param(
    [string]$Distro = 'Ubuntu',
    [string]$User = 'kang'
)
$name = 'KOL 그룹방 수집'
$run = '--headless wsl.exe -d {0} -u {1} -- bash -lc "$HOME/.kol-telegram/repo/collector/run_groups.sh"' -f $Distro, $User
$action = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument $run
$trigger = New-ScheduledTaskTrigger -Daily -At '00:20'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Korea KOL Index: 텔레그램 그룹방의 날짜별 대화 수를 세어 저장소에 올린다.' -Force | Out-Null
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State | Format-List
