---
name: rk3588-serial-debug
description: Debug Firefly ROC-RK3588-RT over UART2 (COM3 @ 1500000 8N1) using rk3588-hil-mcp tools safely.
---

# RK3588 Serial Debug Workflow

## 1. Подключение и пассивное наблюдение (Tier 0)
1. Проверь доступные порты через `serial_list_ports`.
2. Открой постоянную сессию через `serial_open(port="COM3", baud=1500000)`.
3. Читай новые строки по курсору `since_seq` через `serial_read(since_seq=...)`, чтобы не терять сообщения между шагами.
4. Запусти `serial_analyze_boot()` для получения структурированного отчёта:
   - текущая стадия загрузки (`IDLE` → `DDR` → `SPL` → `BL31` → `UBOOT` → `KERNEL` → `SYSTEMD` → `LOGIN`),
   - `panics`, `alerts` (например, `PARTUUID=... does not exist`), `probe_errors`,
   - найденные IP-адреса и сетевые интерфейсы (`end0`, `end1`, `enP4p65s0`, `wlx*`).

## 2. Активные действия (Tier 1 — только после подтверждения)
- Перед вызовом `serial_send`, `linux_serial_exec`, `uboot_interrupt_and_run`, `power_cycle` или `power_set`:
  1. Покажи пользователю точную команду и ожидаемый эффект (при необходимости сначала с `dry_run=True`).
  2. Получи явное подтверждение пользователя.
  3. Вызови инструмент с `user_confirmed=True`.
- Никогда не угадывай пароли, если консоль находится на `login:` или `Password:`.
- Никогда не передавай экранированный `\r` в `serial_send(data=...)`; для пробуждения консоли используй `data=""` с `append_newline=True`.
- На Ubuntu 26.04 Resolute systemd shell integration отправляет OSC 3008 (`\x1b]3008;...\x1b\\`). В `tools/hil-mcp/serial_worker.py` и `server.py` добавлена очистка ST-терминатора и устойчивый парсинг; если текущий запущенный процесс MCP ещё старый и `linux_serial_exec` вернул пустой `output`, дочитай вывод через `serial_read(since_seq=...)`.
- Всегда закрывай `COM3` через `serial_close()` по завершении работы.
