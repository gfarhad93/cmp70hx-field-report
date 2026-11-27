# Разблокировка CMP 70HX: процедура и грабли

> Основная версия — английская: [`01-unlock.md`](01-unlock.md). Этот файл — русский перевод.

## Что именно залочено

CMP 70HX (GA104, 8 ГБ) — майнинговая карта. NVIDIA ограничила её не архитектурно, а в
прошивке/драйвере: **потолок issue-rate ≈ 1/32** — вычислительные инструкции выдаются
примерно в 32 раза реже. Клоки штатные (1545/9501 МГц), питание ниже потолка (80 Вт из 220).

Замер «до»: fp16-матмул **1.40 TFLOP/s** при ожидаемых для 30 SM Ampere ~25–35.

**Что лок не ограничивает:** память (608 ГБ/с доступны) и клоки. Поэтому memory-bound
нагрузки страдают меньше, чем compute-bound.

**Что анлок не даёт:** 30 SM / 3840 ядер — это OTP-маска, а не софтовая блокировка.
48 SM не будет никогда (подтверждено read-only снимком регистров в проекте nvlight).

## Инструменты

Рекомендуемый — [Yrun00/cmp70hx-linux-unlock](https://github.com/Yrun00/cmp70hx-linux-unlock)
(v0.2.6). Он собирает патченный `nvidia.ko` из **аутентичного** исходника NVIDIA,
активирует по выбранным картам (гейт по BDF + PCI ID `10de:248a`), проверяет регистры
и умеет откат.

Альтернативы:
- composite-модуль из [Manglobite/inference-cmp70-tuning](https://github.com/Manglobite/inference-cmp70-tuning)
  (патч извлечён из закрытого ForgeMiner; рабочий, но провенанс хуже);
- [nvlight/cmp70hx-unlock](https://github.com/nvlight/cmp70hx-unlock) — UEFI-загрузчик
  под Windows, для Linux-сервера не подходит (и там же объяснение, почему Gen2 недостижим).

## Предусловия

| Требование | Проверка |
|---|---|
| Linux x86_64, заголовки ядра | `ls /lib/modules/$(uname -r)/build` |
| Драйвер **610.43.03 open** | `modinfo -F license nvidia` → `Dual MIT/GPL` |
| Secure Boot **выключен** | `mokutil --sb-state` → `SecureBoot disabled` |
| Нет потребителей GPU | `fuser -v /dev/nvidia*` пусто |
| Окно на перезагрузку | да |

## Аутентичность исходника

```bash
curl -LO https://download.nvidia.com/XFree86/NVIDIA-kernel-module-source/NVIDIA-kernel-module-source-610.43.03.tar.xz
sha256sum NVIDIA-kernel-module-source-610.43.03.tar.xz
# 7e118923c7a23edc36114d63273a46e3e04e9af98695a42203e7ac2dfe9fc1dc
```

Этот же sha256 требует установщик — то есть **никаких сторонних бинарей не нужно**.
Патч-оверлей (6 файлов, ~1263 добавленные строки) проверяем глазами: нет сети, нет
`exec/system()`, нет записи файлов, нет аллокаций; доступ к регистрам ограничен окном
BAR0 (`0x88000`, `0x88fe8`, `0x823800/830/834/b04`, `0x8c1c0`), все записи —
read-modify-write с проверкой чтением и откатом при неудаче.

## Установка драйвера 610.43.03 (open)

```bash
sudo systemctl stop nvidia-persistenced
sudo apt purge $(grep -v linux-firmware nvidia-packages.txt | cut -d: -f1)
sudo sh NVIDIA-Linux-x86_64-610.43.03.run --silent --kernel-module-type=open \
     --module-signing-secret-key=/var/lib/shim-signed/mok/MOK.priv \
     --module-signing-public-key=/var/lib/shim-signed/mok/MOK.der \
     --no-x-check --no-nouveau-check --disable-nouveau --no-backup
sudo depmod -a && sudo update-initramfs -u -k all
```

## Сборка и активация

```bash
python3 cmp70hx.py configure --cards 0000:01:00.0,0000:06:00.0,0000:07:00.0 \
        --gfx "" --output host.json          # compute-only, без GFX/MME/PCIe
python3 cmp70hx.py build  --config host.json --archive kms.tar.xz --output build --jobs 4
sudo /usr/src/linux-headers-$(uname -r)/scripts/sign-file sha256 \
     /var/lib/shim-signed/mok/MOK.priv /var/lib/shim-signed/mok/MOK.der build/nvidia.ko
sudo python3 cmp70hx.py seal    --build build
sudo python3 cmp70hx.py install --build build --ack-shared-driver
sudo python3 cmp70hx.py apply   --ack-shared-driver
sudo python3 cmp70hx.py status  --verify
sudo systemctl enable cmp70hx-unlock.service
```

Сборка модуля занимает ~3 минуты на 4 ядрах. Активация — несколько секунд, но требует,
чтобы **никто не держал** `/dev/nvidia*`: останавливайте стенд/ComfyUI/persistenced.

## Верификация

```bash
modinfo -F srcversion /usr/local/lib/cmp70hx/nvidia.ko   # загруженный модуль должен совпасть
cat /sys/module/nvidia/srcversion
python3 -c "import torch,time; ..."                      # матмул: ожидаем 34+ TFLOP/s
```

Регистры после активации: `0x823804=0xffffffff`, `0x82381c=0x88888888`, `0x823820=0x8`,
`0x823830=0x3`, `0x823834=0x3`.

## Откат

1. `sudo systemctl disable cmp70hx-unlock`
2. `sudo touch /etc/cmp70hx.disabled` → перезагрузка
3. `sudo python3 cmp70hx.py uninstall`
4. Или просто вернуть штатный драйвер: `apt install nvidia-driver-580-server` (или что было).

VBIOS не прошивается — «кирпич» получить нельзя. Худший сценарий: карта не инициализируется,
лечится перезагрузкой/откатом модуля.

## Четыре стены, в которые мы упёрлись

**1. Secure Boot → `lockdown=integrity` запрещает доступ к PCI BAR.**
Установщик читает регистры через `mmap` файла `/sys/bus/pci/devices/<bdf>/resource0`.
При включённом Secure Boot ядро входит в lockdown, и `mmap` возвращает `EPERM`:

```
Lockdown: python3: direct PCI access is restricted
mmap(resource0, ACCESS_READ) -> EPERM
```

Подпись модуля (MOK) этого **не решает** — она про модули, а не про доступ к BAR.
Лечится только выключением Secure Boot в BIOS (`Boot → Secure Boot → OS Type: Other OS`).

**2. MOK-менеджер не всегда показывается.** После `mokutil --import` синий экран
MokManager при загрузке может не появиться с первого раза. Повторяйте импорт и смотрите
на экран с первой секунды. Если не выходит — выключите Secure Boot.

**3. После удаления Ubuntu-пакетов nvidia карты захватывает nouveau.**
`modprobe nvidia` → `No such device`, в dmesg `GPU … is already bound to nouveau`.
Файл `nvidia-installer-disable-nouveau.conf`, который создаёт `.run`, может оказаться
**пустым**. Лечение:

```bash
sudo printf "blacklist nouveau\noptions nouveau modeset=0\n" \
     > /etc/modprobe.d/nvidia-installer-disable-nouveau.conf
sudo modprobe -r nouveau && sudo modprobe nvidia
sudo update-initramfs -u
```

**4. Порядок сервисов.** Голосовой стенд грузит torch и занимает `nvidia_uvm`; если он
стартует раньше активатора, `apply` падает с `Module nvidia_uvm is in use`, а карты
остаются залоченными. В юните стенда обязательны:

```ini
Requires=cmp70hx-unlock.service
After=network.target cmp70hx-unlock.service
```

Мы дополнительно обернули активацию в ретраи (3 попытки по 15 с): при загрузке
`nvidia-smi` из самого активатора иногда ещё держит модуль, когда следующая стадия
пытается его выгрузить.

## Эксплуатация

- **Не обновлять ядро** без пересборки модуля: `apt-mark hold linux-image-* linux-headers-*`.
- `nvidia-smi -lgc 1545` не переживает ребут — вынести в oneshot-юнит.
- Признак «анлок отвалился»: матмул 1.4 TFLOP/s вместо 34.5.
