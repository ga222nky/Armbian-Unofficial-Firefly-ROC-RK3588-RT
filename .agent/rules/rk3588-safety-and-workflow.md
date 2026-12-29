# RK3588 Linux Forge — Safety & Workflow Rules

## Безопасность стенда (3 уровня)
- **Tier 0 (автономно):** чтение COM-лога (`serial_read`, `serial_search_log`, `serial_analyze_boot`), список портов/Maskrom-устройств, сборка образов и DTB.
- **Tier 1 (требует подтверждения пользователя):** `serial_send`, `uboot_interrupt_and_run`, `linux_serial_exec`, `power_cycle`, `power_set`. Всегда сначала покажи пользователю точную команду/действие и дождись явного подтверждения, затем передавай `user_confirmed=True`.
- **Tier 2 (критично):** `maskrom_backup_emmc`, `flash_sd_image`, `maskrom_flash_emmc`. Запись во внутреннюю **eMMC** строго запрещена без подтверждённого бэкапа Stage 0 (`backups/factory/*/BACKUP_VERIFIED.json`).

## Гигиена репозитория
- Сохраняй все `.md`, `.sh`, `.yml`, `.yaml`, `.j2`, `.conf`, `.csc`, `.patch`, `.py` в **UTF-8 без BOM** и с окончаниями строк **LF (`\n`)**.
- Не изменяй файлы напрямую внутри `/opt/armbian-build` на `buildstation` — все правки вноси в `armbian-overlay/` и синхронизируй через `armbian-overlay/sync-to-vm.ps1`.
- Сборку Armbian (`./compile.sh`) на `buildstation` запускай строго от пользователя **`ganky`**, не от `root`.
- Все изменения DTS фиксируй минимальными патчами и обязательно проверяй результат декомпиляцией `dtc -I dtb -O dts`.
