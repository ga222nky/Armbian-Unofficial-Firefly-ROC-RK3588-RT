# 05. Настройка Linux Build VM, Windows-хоста и физического стенда

## 1. Спецификация Linux Build VM

### 1.1. Рекомендуемая ОС

- **Ubuntu 24.04 LTS Server** (рекомендуемый вариант по умолчанию) или **Fedora Server 43/44**.
- Поскольку вся сборка идёт внутри контейнеров (Docker/Podman), выбор гостевой ОС не ограничивает список собираемых дистрибутивов (Ubuntu и Fedora собираются одинаково).

### 1.2. Ресурсы VM

| Ресурс | Минимум | Рекомендуется | Комментарий |
|---|---|---|---|
| **vCPU** | 6 | **8–12** | Ускоряет сборку ядра, U-Boot и `ffmpeg`/`mesa` |
| **RAM** | 12 ГБ | **16–32 ГБ** | Текущий WSL2 (3.8 ГБ) недостаточен для линковки ядра и rootfs |
| **Диск** | 100 ГБ SSD | **150–250 ГБ NVMe/SSD** | ФС `ext4`/`xfs` **нативно в VM** (не собирать в SMB/9p shared folders!) |
| **Сеть** | **Bridged LAN** | **Bridged LAN + static IP** | NAT **не подходит** для TFTP/NFS-загрузки с физической платы |

---

## 2. Пошаговая подготовка Linux Build VM

Ниже приведены ориентировочные команды для **Ubuntu 24.04 LTS Server** (на Fedora заменяются на эквиваленты `dnf` и `podman`).

### Шаг 1. Базовые пакеты и каталоги

```bash
sudo apt update && sudo apt install -y \
  openssh-server git rsync make python3 python3-venv ccache \
  curl jq zstd ca-certificates uidmap

sudo mkdir -p /opt/rk3588-forge /srv/tftp/rk3588 /srv/nfs/rk3588 /var/cache/rk3588-ccache
sudo chown -R "$USER":"$USER" /opt/rk3588-forge /srv/tftp/rk3588 /var/cache/rk3588-ccache
```

### Шаг 2. Docker (или Podman) и эмуляция `arm64` (`binfmt_misc`)

Установить Docker Engine (по официальной инструкции Docker) либо `podman`, добавить текущего пользователя в группу `docker`, затем зарегистрировать QEMU-эмуляцию для сборки rootfs (`mmdebstrap`/`dnf5`):

```bash
sudo apt install -y qemu-user-static binfmt-support
docker run --privileged --rm tonistiigi/binfmt --install arm64

# Проверка (должно вывести: aarch64)
docker run --rm --platform linux/arm64 alpine uname -m
```

### Шаг 3. TFTP-сервер (`tftpd-hpa`)

```bash
sudo apt install -y tftpd-hpa
sudo tee /etc/default/tftpd-hpa >/dev/null <<'EOF'
TFTP_USERNAME="tftp"
TFTP_DIRECTORY="/srv/tftp"
TFTP_ADDRESS=":69"
TFTP_OPTIONS="--secure"
EOF
sudo systemctl enable --now tftpd-hpa
```

### Шаг 4. NFS-сервер (`nfs-kernel-server`)

Замените `192.168.1.0/24` на подсеть вашей домашней/лабораторной LAN:

```bash
sudo apt install -y nfs-kernel-server
echo '/srv/nfs/rk3588 192.168.1.0/24(rw,sync,no_subtree_check,no_root_squash)' \
  | sudo tee /etc/exports.d/rk3588.exports >/dev/null
sudo exportfs -ra
sudo systemctl enable --now nfs-kernel-server
```

### Шаг 5. Межсетевой экран (только локальная подсеть)

```bash
sudo ufw allow from 192.168.1.0/24 to any port 22 proto tcp
sudo ufw allow from 192.168.1.0/24 to any port 69 proto udp
sudo ufw allow from 192.168.1.0/24 to any port 2049
sudo ufw allow from 192.168.1.0/24 to any port 111
sudo ufw enable
```

*(Дополнительно: в VM убедиться, что задан статический IP, например `192.168.1.50`, и плата пингуется с VM по этому же L2-сегменту.)*

---

## 3. Подготовка Windows-хоста

1. **SSH-ключ к Build VM** (PowerShell):
   ```powershell
   ssh-keygen -t ed25519 -C "rk3588-forge"
   # Скопировать публичный ключ ~/.ssh/id_ed25519.pub в ~/.ssh/authorized_keys на VM
   ```
   Добавить в `C:\Users\<user>\.ssh\config`:
   ```text
   Host rk3588-build-vm
       HostName 192.168.1.50
       User <vm-user>
       IdentityFile ~/.ssh/id_ed25519
       ServerAliveInterval 30
   ```
2. **Окружение Python для `rk3588-hil-mcp`** (создаётся в Phase 2):
   - отдельный `venv` в `tools/hil-mcp/.venv` (Python 3.11+);
   - регистрация MCP-сервера в настройках Antigravity (транспорт `stdio`, путь к `configs/bench.yaml`).
3. **Утилиты Rockchip для Maskrom (резервный бэкап и восстановление):**
   - установить официальный драйвер Rockchip **DriverAssitant**;
   - распаковать **RKDevTool** (и опционально консольный `upgrade_tool`) в выделенный каталог вне репозитория.

---

## 4. Физический стенд (BOM) и правила подключения

| Компонент | Требования / рекомендации | Назначение |
|---|---|---|
| **USB-UART адаптер (3.3V TTL)** | Чип **CH343**, **FT232RL** или **CP2102N** (стабильная работа на **1 500 000 бод**) | Отладочная консоль UART2 (`COMx`) |
| **Провода Dupont (3 шт.)** | Мама–мама (или по разъёму платы) | Соединение `GND↔GND`, `TX↔RX`, `RX↔TX` |
| **Кабель USB-C (Data)** | Качественный кабель с линиями данных | Режим **Maskrom**, бэкап и восстановление eMMC |
| **Патч-корд Ethernet (Cat5e/6)** | Подключение в тот же свитч/роутер, что и Bridged VM | TFTP/NFS netboot, SSH, `iperf3` |
| **microSD карта** | **32–64 ГБ**, класс **A2 / U3** (Samsung/SanDisk) | Безопасная первичная обкатка образов |
| **Блок питания DC 12V** | 12V / 3–5A, штекер 5.5×2.1 мм (штатный для ROC-RK3588-RT) | Питание платы |
| **Автосброс питания (опц.)** | **Вариант А:** USB-реле в разрыв линии `+12V DC` (контакты ≥5A) <br>**Вариант Б:** Wi-Fi умная розетка с локальным API (**Tasmota** / **Shelly**) в разрыв 220V | Автоматический `power_cycle` при зависаниях ядра |

> [!CAUTION]
> **Техника безопасности по UART:**
> - **Никогда** не подключайте вывод `VCC` (`3.3V` или `5V`) с USB-UART адаптера к гребёнке UART платы — достаточно трёх проводов (`GND`, `TX`, `RX`).
> - Убедитесь, что перемычка уровня на адаптере выставлена строго в **`3.3V`**, а не `5V`.
