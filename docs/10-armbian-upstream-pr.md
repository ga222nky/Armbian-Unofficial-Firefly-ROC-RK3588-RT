# Внесение Firefly ROC-RK3588-RT в официальный Armbian

Эта инструкция описывает, как официально добавить **Firefly ROC-RK3588-RT v1.0** в экосистему Armbian, чтобы получить:
- **страничку устройства** на `armbian.com` и карточку в **Armbian Imager**,
- **автоматические rolling-сборки прошивок** по мере обновления `armbian/build` и ядра.

---

## 1. Как устроена публикация плат в Armbian

В Armbian поддержка новых плат разделена на два репозитория:

| Репозиторий | Что отправляем | Что получаем после мержа |
|---|---|---|
| **`armbian/build`** | `config/boards/firefly-roc-rk3588-rt.csc` + патчи DTS в `patch/kernel/...` | Плата официально входит в `armbian/build`; **`armbian/community`** начинает автоматически собирать и публиковать образы |
| **`armbian/armbian.github.io`** | Фото платы `board-images/firefly-roc-rk3588-rt.png` (и опционально `board-pinouts/`) | Автоматически генерируется страница устройства на `armbian.com/download` и карточка в Armbian Imager |

*(Расширение `.csc` означает **Community Supported Configuration** — стандартный уровень для новых плат от сообщества; после появления стабильного мейнтейнера и upstream DTS в Linux плату можно перевести в `.conf` — Standard/Official Supported.)*

---

## 2. Подготовленный пакет в этом репозитории

В папке [upstream-armbian/](file:///c:/ai_projects/linux_works/upstream-armbian/) уже лежат готовые файлы с вашим `BOARD_MAINTAINER="ga222nky"` и `Signed-off-by: ga222nky <gmnie@ya.ru>`:

- `upstream-armbian/armbian-build/config/boards/firefly-roc-rk3588-rt.csc`
  - `BOARD_NAME="ROC-RK3588-RT"` (без дублирования вендора `Firefly`);
  - только ветка **`edge`** (mainline Linux 7.4), так как в `armbian/build/patch/kernel/rk35xx-vendor-6.1/README.md` запрещено класть патчи (их принимают напрямую в `armbian/linux-rockchip`);
  - используются значения Armbian по умолчанию: удалены `OVERLAY_PREFIX_BOARD`, `FULL_DESKTOP`, `BOOT_LOGO` и `SERIALCON`.
- `upstream-armbian/armbian-build/patch/kernel/archive/rockchip64-7.4/board-firefly-roc-rk3588-rt-enable-npu.patch`
  - `vdd_npu_s0` (`rk8602@42`) без `regulator-always-on;` (сохранён `regulator-boot-on;`); проверено на живой плате на `7.4.0-edge-rockchip64`: `vdd_npu_s0 use=1` вместо `2`, все `npu*` домены питания в `off-0`/`suspended` в простое;
  - результат Teflon (`MobileNet v1 quant`, 50 runs / 10 warmup / 4T): `4.46 ms / 224.1 FPS` (`4.00×` vs CPU `17.84 ms / 56.0 FPS`), `Top-1 736/736 match=True`, `Top-5 5/5`, `28/31` ops offloaded; повторный цикл OFF->ON->OFF run #2 стабилен (`7.17 ms / 139.5 FPS`, `Top-1 match=True`), 0 ошибок Rocket/IOMMU/rk8602; лог: `logs/serial/resolute-edge-7.4-npu-no-always-on-20261231.log`.
- `upstream-armbian/PR-TEMPLATE-armbian-build.md` — готовый текст Pull Request для `armbian/build` по официальному шаблону.
- `upstream-armbian/PR-TEMPLATE-armbian-github-io.md` — готовый текст Pull Request для `armbian/armbian.github.io`.

*(При желании позже можно отдельно отправить DTS-патч для BSP 6.1 из `armbian-overlay/kernel/rk35xx-vendor-6.1/` в `armbian/linux-rockchip`, и после его мержа добавить `vendor` в `KERNEL_TARGET`.)*

---

## 3. PR #1: `armbian/build`

1. Сделайте форк `https://github.com/armbian/build` на аккаунт `ga222nky`.
2. Клонируйте форк и создайте ветку:
   ```bash
   git clone https://github.com/ga222nky/build.git armbian-build-pr
   cd armbian-build-pr
   git checkout -b add-firefly-roc-rk3588-rt
   ```
3. Скопируйте файлы из `upstream-armbian/armbian-build/` в корень форка:
   ```bash
   cp -r /path/to/Armbian-Unofficial-Firefly-ROC-RK3588-RT/upstream-armbian/armbian-build/* .
   ```
4. Обязательно проверьте локальную сборку в чистом форке (без `userpatches/`):
   ```bash
   ./compile.sh build BOARD=firefly-roc-rk3588-rt BRANCH=edge RELEASE=resolute BUILD_MINIMAL=no BUILD_DESKTOP=no
   ```
   При желании также проверьте `BRANCH=vendor RELEASE=noble`.
5. Закоммитьте и отправьте ветку:
   ```bash
   git add config/boards/firefly-roc-rk3588-rt.csc patch/kernel/
   git commit -s -m "Add Firefly ROC-RK3588-RT (CSC)"
   git push -u origin add-firefly-roc-rk3588-rt
   ```
6. Откройте Pull Request в `armbian/build` (`main`), используя текст из `upstream-armbian/PR-TEMPLATE-armbian-build.md`.

### Что проверить перед открытием PR #1
- Патчи не ломают сборку других плат `rockchip64` / `rk35xx`.
- В `PR` явно перечислено, что работает (`boot`, `eMMC`, `microSD`, `enP4p65s0` 2.5G, `USB`, `HDMI`, `Mali-G610` Panthor/PanVk, `Rocket NPU` Teflon, `V4L2/RGA3`) и что пока не проверено (`end0`/`end1` link test, `DisplayPort`).
- Указана ссылка на логи проверок в `https://github.com/ga222nky/Armbian-Unofficial-Firefly-ROC-RK3588-RT`.

---

## 4. PR #2: `armbian/armbian.github.io` (страничка устройства)

После (или одновременно с) PR #1:

1. Подготовьте фото платы **Firefly ROC-RK3588-RT**:
   - Формат: **PNG** (предпочтительно с прозрачным или нейтральным фоном).
   - Имя файла **строго равно** имени `.csc` без расширения:
     ```text
     board-images/firefly-roc-rk3588-rt.png
     ```
   - *(Опционально)* схему распиновки можно положить в `board-pinouts/firefly-roc-rk3588-rt.png`.
2. Сделайте форк `https://github.com/armbian/armbian.github.io` на `ga222nky`.
3. Добавьте изображение в `board-images/firefly-roc-rk3588-rt.png` и откройте Pull Request в `main`, используя шаблон `upstream-armbian/PR-TEMPLATE-armbian-github-io.md`.
4. После мержа обоих PR скрипты синхронизации Armbian автоматически подтянут метаданные из `firefly-roc-rk3588-rt.csc`, создадут страницу устройства на `armbian.com` и добавят карточку в **Armbian Imager**.

---

## 5. Дальнейшее развитие (опционально)

- **Upstream Linux kernel**: отправить патч `board-firefly-roc-rk3588-rt-enable-npu.patch` (включение `&i2c1` / `vdd_npu_s0` / `&rknn_core_0..2` / `&rknn_mmu_0..2` в `arch/arm64/boot/dts/rockchip/rk3588-roc-rt.dts`) в рассылку `linux-rockchip@lists.infradead.org` — после попадания в mainline-ядро патч в Armbian станет не нужен.
- **Перевод `.csc` → `.conf`**: когда плата стабильно собирается и поддерживается на нескольких релизах, можно предложить перевод в официальный статус (`.conf`).
