# Отправка патча Rocket NPU в апстрим `linux-rockchip`

Эта инструкция описывает процесс подготовки, проверки и отправки патча для **Firefly ROC-RK3588-RT** в апстрим ядра Linux (дерево мейнтейнера Rockchip **Heiko Stuebner**: `mmind/linux-rockchip.git`, ветка `v7.5-armsoc/dts64`).

---

## 1. Патч в репозитории

- **Файл**: [0001-arm64-dts-rockchip-Enable-the-NPU-on-ROC-RK3588-RT.patch](file:///c:/ai_projects/linux_works/upstream-linux/0001-arm64-dts-rockchip-Enable-the-NPU-on-ROC-RK3588-RT.patch)
- **Целевой файл в ядре**: `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts`
- **База**: Linux 7.4 `0c2c0b6cdd71` (совпадает 1-в-1 с веткой `v7.5-armsoc/dts64` в `git.kernel.org/pub/scm/linux/kernel/git/mmind/linux-rockchip.git`)
- **Автор / DCO**: `Artem Plotnikov <gmnie@ya.ru>` (`Suggested-by: Igor Velkov <iav@iav.lv>`)

### Соблюдённые правила апстрима `linux-rockchip`
- Строгий алфавитный порядок узлов:
  - `&i2c1` между `&i2c0` и `&i2c3` (`fcs,suspend-voltage-selector` выше `regulator-name`, без `regulator-always-on;`, `regulator-boot-on;` сохранён).
  - `&pd_npu` между `&pd_gpu` и `&pinctrl`.
  - `&rknn_core_0..2` и `&rknn_mmu_0..2` между `&pwm15` и `&saradc`.
- Ширина строк commit message ≤72 символов.
- `scripts/checkpatch.pl --strict`: **`total: 0 errors, 0 warnings, 0 checks`**.
- `git apply --check --verbose` и компиляция `aarch64-linux-gnu-cpp` + `dtc`: **без новых предупреждений и ошибок**.

---

## 2. Получатели (`scripts/get_maintainer.pl`)

**`To:`**
- `Rob Herring <robh@kernel.org>`
- `Krzysztof Kozlowski <krzk+dt@kernel.org>`
- `Conor Dooley <conor+dt@kernel.org>`
- `Heiko Stuebner <heiko@sntech.de>`

**`Cc:`**
- `Cristian Ciocaltea <cristian.ciocaltea@collabora.com>`
- `Kaison Deng <dkx@t-chip.com.cn>` *(автор исходного `rk3588-roc-rt.dts`)*
- `Igor Velkov <iav@iav.lv>`
- `devicetree@vger.kernel.org`
- `linux-arm-kernel@lists.infradead.org`
- `linux-rockchip@lists.infradead.org`
- `Artem Plotnikov <gmnie@ya.ru>`

---

## 3. Отправка через `git send-email` (`smtp.yandex.ru:465`, SSL)

> [!IMPORTANT]
> **Никогда не сохраняйте пароль приложения Яндекс ID в репозиторий или файлы проекта.**
> При запуске без `sendemail.smtppass` утилита `git send-email` сама интерактивно запросит пароль в терминале.

### 3.1. Тестовая отправка только самому себе

```powershell
& "C:\Program Files\Git\cmd\git.exe" send-email `
  --no-chain-reply-to `
  --suppress-cc=all `
  --confirm=never `
  --smtp-server=smtp.yandex.ru `
  --smtp-server-port=465 `
  --smtp-encryption=ssl `
  --smtp-user=gmnie@ya.ru `
  --from="Artem Plotnikov <gmnie@ya.ru>" `
  --to="Artem Plotnikov <gmnie@ya.ru>" `
  "c:\ai_projects\linux_works\upstream-linux\0001-arm64-dts-rockchip-Enable-the-NPU-on-ROC-RK3588-RT.patch"
```

### 3.2. Боевая отправка в `linux-rockchip`

```powershell
& "C:\Program Files\Git\cmd\git.exe" send-email `
  --no-chain-reply-to `
  --suppress-cc=all `
  --smtp-server=smtp.yandex.ru `
  --smtp-server-port=465 `
  --smtp-encryption=ssl `
  --smtp-user=gmnie@ya.ru `
  --from="Artem Plotnikov <gmnie@ya.ru>" `
  --to="Rob Herring <robh@kernel.org>" `
  --to="Krzysztof Kozlowski <krzk+dt@kernel.org>" `
  --to="Conor Dooley <conor+dt@kernel.org>" `
  --to="Heiko Stuebner <heiko@sntech.de>" `
  --cc="Cristian Ciocaltea <cristian.ciocaltea@collabora.com>" `
  --cc="Kaison Deng <dkx@t-chip.com.cn>" `
  --cc="Igor Velkov <iav@iav.lv>" `
  --cc="devicetree@vger.kernel.org" `
  --cc="linux-arm-kernel@lists.infradead.org" `
  --cc="linux-rockchip@lists.infradead.org" `
  --cc="Artem Plotnikov <gmnie@ya.ru>" `
  "c:\ai_projects\linux_works\upstream-linux\0001-arm64-dts-rockchip-Enable-the-NPU-on-ROC-RK3588-RT.patch"
```

---

## 4. Отслеживание статуса и отправка `v2`

- **Отправленный патч (v1, `2026-12-31`)**:
  - `Message-ID`: `<20261231005316.934-1-gmnie@ya.ru>`
  - Ссылка lore: https://lore.kernel.org/r/20261231005316.934-1-gmnie@ya.ru
  - Короткая ссылка: https://patch.msgid.link/20261231005316.934-1-gmnie@ya.ru
- **Архив рассылки**: https://lore.kernel.org/linux-rockchip/
- **Patchwork**: https://patchwork.kernel.org/project/linux-rockchip/list/
- **Как отправить `v2`**, если мейнтейнеры попросят правки (например, убрать `regulator-boot-on;`):
  1. Сгенерировать патч с флагом `git format-patch -1 -v 2`.
  2. Добавить описание изменений под строкой `---` (например: `Changes in v2:\n- Drop regulator-boot-on from vdd_npu_s0.`).
  3. Проверить через `./scripts/checkpatch.pl --strict`.
  4. Отправить с `--in-reply-to="<20261231005316.934-1-gmnie@ya.ru>"`.
