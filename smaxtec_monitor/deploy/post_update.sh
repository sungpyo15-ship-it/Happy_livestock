#!/usr/bin/env bash
# 설치·업데이트 후 공통 설정 (여러 번 실행해도 안전) — install.sh·update.sh 가 호출
set -euo pipefail
D=/opt/smxmon/app/smaxtec_monitor/deploy
install -m 755 "$D/backup.sh" /usr/local/bin/smxmon-backup
install -m 755 "$D/restore.sh" /usr/local/bin/smxmon-restore
install -m 755 "$D/schedule.sh" /usr/local/bin/smxmon-schedule
install -m 755 "$D/domain.sh" /usr/local/bin/smxmon-domain
install -m 755 "$D/token.sh" /usr/local/bin/smxmon-token
bash "$D/schedule.sh" apply >/dev/null   # 수집 간격(기본 6시간) 적용
cat > /usr/local/bin/smxmon-validate <<'SH'
#!/usr/bin/env bash
# 판정 기준 검증 — 사용법: sudo smxmon-validate [--days 365] [--anon]
[ "$(id -u)" = 0 ] || { echo "sudo smxmon-validate 로 실행하세요"; exit 1; }
cd /opt/smxmon/app/smaxtec_monitor
set -a; . /etc/smxmon/env; set +a
exec nice -n 10 runuser -u smxmon -- /opt/smxmon/venv/bin/python -m smxmon.cloud validate "$@"
SH
chmod 755 /usr/local/bin/smxmon-validate
cat > /usr/local/bin/smxmon-vaccine <<'SH'
#!/usr/bin/env bash
# 구제역 백신 전후 자료 추출 — 사용법: sudo smxmon-vaccine 목장=접종일 ... (예: 가나=2026-12-01) [--before 7 --after 14]
[ "$(id -u)" = 0 ] || { echo "sudo smxmon-vaccine 로 실행하세요"; exit 1; }
cd /opt/smxmon/app/smaxtec_monitor
set -a; . /etc/smxmon/env; set +a
exec runuser -u smxmon -- /opt/smxmon/venv/bin/python tools/vaccine_export.py "$@"
SH
chmod 755 /usr/local/bin/smxmon-vaccine
cat > /usr/local/bin/smxmon-weather <<'SH'
#!/usr/bin/env bash
# 계절(고온·한파·환절기) 분석용 착유 우군 자료 추출 — 사용법: sudo smxmon-weather [목장이름 ...] [--start 2025-12-01 --end 2026-12-30]
[ "$(id -u)" = 0 ] || { echo "sudo smxmon-weather 로 실행하세요"; exit 1; }
cd /opt/smxmon/app/smaxtec_monitor
set -a; . /etc/smxmon/env; set +a
exec runuser -u smxmon -- /opt/smxmon/venv/bin/python tools/weather_export.py "$@"
SH
chmod 755 /usr/local/bin/smxmon-weather
cat > /usr/local/bin/smxmon-rebuild <<'SH'
#!/usr/bin/env bash
# 화면만 다시 만들기 — smaXtec 접속 없이 저장된 데이터로 모든 계정 앱 화면·리포트 재생성. 사용법: sudo smxmon-rebuild
[ "$(id -u)" = 0 ] || { echo "sudo smxmon-rebuild 로 실행하세요"; exit 1; }
cd /opt/smxmon/app/smaxtec_monitor
set -a; . /etc/smxmon/env; set +a
exec runuser -u smxmon -- /opt/smxmon/venv/bin/python -m smxmon.cloud rebuild
SH
chmod 755 /usr/local/bin/smxmon-rebuild
cat > /usr/local/bin/smxmon-push-test <<'SH'
#!/usr/bin/env bash
# 알림 점검 — 등록된 모든 기기에 점검 알림을 보내고 기기별 결과 표시. 사용법: sudo smxmon-push-test
[ "$(id -u)" = 0 ] || { echo "sudo smxmon-push-test 로 실행하세요"; exit 1; }
cd /opt/smxmon/app/smaxtec_monitor
set -a; . /etc/smxmon/env; set +a
exec runuser -u smxmon -- /opt/smxmon/venv/bin/python -m smxmon.cloud push-test
SH
chmod 755 /usr/local/bin/smxmon-push-test
# 발정 알림 07:00·13:00·19:00 (각 수집 직후) — 켜고 끄기는 관리자 화면에서
cat > /etc/systemd/system/smxmon-heat.service <<UNIT
[Unit]
Description=smaXtec 발정 알림
After=network-online.target
[Service]
Type=oneshot
User=smxmon
WorkingDirectory=/opt/smxmon/app/smaxtec_monitor
EnvironmentFile=/etc/smxmon/env
ExecStart=/opt/smxmon/venv/bin/python -m smxmon.cloud heat
TimeoutStartSec=20min
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/smxmon
UNIT
cat > /etc/systemd/system/smxmon-heat.timer <<UNIT
[Unit]
Description=smaXtec 발정 알림 (07:00·13:00·19:00)
[Timer]
OnCalendar=*-*-* 07,13,19:00:00
[Install]
WantedBy=timers.target
UNIT
# 자동 업무지시 알림 08:00(am) · 14:00(pm) — 켜고 끄기는 관리자 화면에서
for slot in am pm; do
  t=$([ $slot = am ] && echo "08:00:00" || echo "14:00:00")
  cat > /etc/systemd/system/smxmon-dispatch-$slot.service <<UNIT
[Unit]
Description=smaXtec 자동 업무지시 알림 ($slot)
After=network-online.target
[Service]
Type=oneshot
User=smxmon
WorkingDirectory=/opt/smxmon/app/smaxtec_monitor
EnvironmentFile=/etc/smxmon/env
ExecStart=/opt/smxmon/venv/bin/python -m smxmon.cloud dispatch --slot $slot
TimeoutStartSec=20min
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/smxmon
UNIT
  cat > /etc/systemd/system/smxmon-dispatch-$slot.timer <<UNIT
[Unit]
Description=smaXtec 자동 업무지시 알림 ($slot)
[Timer]
OnCalendar=*-*-* $t
[Install]
WantedBy=timers.target
UNIT
done
# 매월 행동 자료 자동 추출 (매월 2일 01:20, 최근 60일 → exports/월별행동/) — smaXtec 행동 KPI 는 약 90일만 보관
cat > /etc/systemd/system/smxmon-monthly.service <<UNIT
[Unit]
Description=smaXtec 월별 행동 자료 추출
After=network-online.target
[Service]
Type=oneshot
User=smxmon
WorkingDirectory=/opt/smxmon/app/smaxtec_monitor
EnvironmentFile=/etc/smxmon/env
Environment=SMX_QUIET=1
ExecStart=/opt/smxmon/venv/bin/python tools/weather_export.py --monthly
TimeoutStartSec=3h
Nice=10
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/smxmon
UNIT
cat > /etc/systemd/system/smxmon-monthly.timer <<UNIT
[Unit]
Description=smaXtec 월별 행동 자료 추출 (매월 2일 01:20)
[Timer]
OnCalendar=*-*-02 01:20:00
Persistent=true
[Install]
WantedBy=timers.target
UNIT
cat > /etc/systemd/system/smxmon-backup.service <<UNIT
[Unit]
Description=smaXtec monitor daily backup
[Service]
Type=oneshot
ExecStart=/usr/local/bin/smxmon-backup
Nice=10
UNIT
cat > /etc/systemd/system/smxmon-backup.timer <<UNIT
[Unit]
Description=smaXtec monitor daily backup (04:40)
[Timer]
OnCalendar=*-*-* 04:40:00
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now smxmon-backup.timer smxmon-dispatch-am.timer smxmon-dispatch-pm.timer smxmon-heat.timer smxmon-monthly.timer >/dev/null 2>&1
if ! ls /var/backups/smxmon/smxmon_*.tar.gz >/dev/null 2>&1; then
  echo "첫 백업 실행..."; /usr/local/bin/smxmon-backup || echo "  ⚠ 첫 백업 실패 — sudo smxmon-backup 으로 다시 확인"
fi
