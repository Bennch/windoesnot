#!/usr/bin/env python3
"""One-time offline bootstrap for WinDoesNot 29/30; no pacman or reboot."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import types
import zlib

MIGRATION = zlib.decompress(base64.b64decode('eNq9XG2T2zaS/q5fgWw2RdKWqLG9m6pTouTszfjKlcR22c7d7o1nFUqERtyhSC1JzVib8n+/p7sBECSlmcld1bkSWyLx0mh0N55+gb78Yrqvq+kyK6a6uFG7Q7Mpi2ejP/zhD/+VFT+Uun5dNmpZ4i9dNNVBbbOrKmmyslBJkaqrfVKlal1Wqj7Ujd6mE24qX2oVvv3p+Wv1/E9RPBq9yVOVFXWT5Dn3x9tv5+osfhKfTZ6dRWqVVBj+WleFziemIc+Z6Vr9+uu322S1yQo9ydLvJt9Ks+/iVVmsf/1VFfpTo5pSNRutrnShq2w1+vXXPCv2nyaPbCMzVqyerxtdcdt1VtWNmVPtd2nSaH5egtZUr5N9LmuvVWJb3WZg0L5R2zLd5zTaB7R3TBlVuskqEKw/JasmP2C0stZ26rFKeOqsUZukVjdJntGUqU+3qvQuT1Z6iz7E4rHK1vze0rMrs4IIwlszWypbM6auCX/32sfqRyF8Ve6Ik0mlwa4bUJHqXNPkYVmAUMtpem+G/QarXiar6/1OZTXWv2toH38uU12PlJpMdpVe59nVplHuT6WTVNF4Y/W20h+qpKjBBzBmppJlWTVMmWH07UZDiI4JDnOnKNW+Tpa5VlN6JTOWdTNp2lEx41s88uZRoVl3NHP8tYyxLBmbBapyWZfEg3Z/bqusofXXxLl/1NjQ0fknbNeKFj1TZ6q8VlOQBubvdnm2IvrG6onaVSU+bVXJK9rvdlgrWJsnB5KVkFa9KdF3q+s6uYKQ6TyvhRk1yWIJUfwEuRgtNZSJKKA1Z8UVOA5VHGVbGhGbc7VLqlrb77S6Jtu67+tV0eT2C5i4ybOl/cqrMZ/L2n6qXN96s28y17neL7GmFch1Tw7uI7Zot85yPVpX5VbtkobmUeblW3yFlLx6vXj57vx88eJvH87fq7n6+k/qkXpy9tT+M3r/4fmH88UPr97hZXCTVFOMMb3NihQ2BwzmTZ84xQpGP56fv138/Pzdj+fc40vVtp1ca70LRn9588vrD4s3b/H/Lx+ojW5WgxErvSoh/Yc4zVi6UtuP6bmLFteTOGl7vaMulYaN2e7AkbAK/h6K3VnBXh3KOvx+NsmbOvo+wqePj8OP6WP6NOEPePr9R7ZPfwyi0WgEAYWo7QvIzoJ1OiySrY5mI9ItyME73ewryLixRetkm5Gqiebmet3Yz2lZ6GisYJdf4xMbaJKr7KpwZpDEiobdJs1qg0XY9cTrfZ7zQ5l8JHotE/PziyeXsEpFY749vYzIRtkvZCtIQXhincP60afxSHl/2s7PLonIs6gdou1jGGIM48IQHtJmGJZYozVnqZM30M8gL5NUV1PzOuC2GL8wpxgtP6sXaVaFZiBvjReX/oprVuRwxyyEHWz5B0NR8QidlZn1rdWOZiAlCSM+KWluflYfthCQa/M47G73LmaeE0/ko5pDIkWgtklWsKwEkZUVWjAmKa50tauIqfRgLMdBKzV/2ehkp1abBO1gxg+ylmS1TQosk9nLOvYNxIbpJMsBO5bD3GgsOYPF3a5rMm50cByMAXcStM50ntImWINrFuMTww1huxpqZ1hMZPAawVUZ40KWGlyqx+4Jz58Gl+1GkcHBKAuAhCzVZhoaKK5hk5swuji7bHcFQKJBa+oU02dvw5ieGJZcF2nI0j7m5mi3qLN/ed+2ZGUXRR111MFY2LjeJE///HWIU6YKecwo1gUdGWEUxRv9Kc2udE0Ty64l1XbBO8d7H1atPIOjz6stH6Dgv+xYqmjjDfwYM/7AO+xDBg6lal8YCVI/fXivdL1Kdjg+cOponNU0Js6vmk6SHvgqdw3xvdmg7dWGjyKIxDUdTnxSCQ0MV5YlpvTwAQ/Lew30U+6hstMHWVo65mhaEBer14xBKs0CkBROnTFpTijioJaaqLarg6yQQbkVPPVpk+xreiyvaaBVWaWE09ZJlu9hkS1DZcMIXBgrwfy2JoG/wWR0zg5sHzGtDlkRV3lS19n6IB3VF1BIH7MEAwsS1NcZZCoVu/PlqR0AyTq70UPWGwyA5wdANTqDkwp23oy2SdAnUdDpHNsC9HCTrbTlJ0QLzDSMbDaQ/FVSkEovtcIW1DVYJpual1cwJ4btvD0LM+RcGZ7w+WmWav6VnaXDjnBT3JCFaOJK/3NPqNcTAWbNREaMDZEdO2wZH1jv43jfIPLsKNkLNuE+vZ29+mj3Ijj/pFfvQV8zn94zA4/Jhr0zLAnhooFj0R/5BW/P/BgnHjDWUFq6O+mvUBi2FNm1/GKZ651+R49Ic7qDGljc4QFGG3H08IH19E4dA2MCMdm52O//62iEiMyI6JfrIiQ6WbeeELPpCYEm96A7NF5hWDP+kw7iGLIXfkSdrDVzYko2klyBwJhxsVAyLBa2NDzu4odpl3Zn1/gsdovgLgvjYhgo8kV/4Y8CK8TdubtCPnznQMNwfbax5QKZE6Isu9qTK7iGwSEnzhEaEKSZEAzw9OGpW5UT4R4RJ9Xh2HBPGKy4oegLbdjvGuMZC4kdwmz5nYrkOIGTAOpABldYYg/LoD25+ihFxo9ONzBrcAdHVyLtCh8mkvaEM2MEBkU5GGck8Qiy61BB4ES3lsFzY/g16PIwU6VvsnJP2kvuS0ziWoc8gs/UKIYVCwNv4kDm0p9W8P9V+Ob9eVWV1Vj9Z5LvNX+Ojs7CAN5iYfd47i9zyBiAGcE8whIxqhjMspfAz4J4HHbV6vEzA4ztjOZg8o8G8+huZbJow8ws/e05/sGLwlzl5VJ1VRv7kSFkxU4MDOLjZwzwB3YvNqM9R2wlVY/PJq/NcU1KUOOgRpRLIjhyMBwE2HETKIIPPWJn4kU3mDNCejQUAY5tLJKm3GYr2fmxyEK63+7q8LfOrs/8jfocAY8HH4uuLBhRaCegNRH6Av9ENCWasgVSY2XIdWLgDoVd8KjaJrlZmRCfxm4wBy14UR255w1LslqPOkpVbUluRiPGa+oF+PNWojLhORMM0NXCbNpLE52BqrYRmyUe7As+MCAzGcA1nAxwHNJKa9iQVdkmBE4tPGc3SIC9CVEustQH9TekKRDisEWfFly1MU3gHE8N4XJU2S6MfMAESNt65lVwcTb5t2Syvvzt2dPPwVgm8QWa+NNhAhwpNmyWSvXqh6DjzfAQNgjRwbyOa5Pveth3TOdrM2mDYXy+ddpM9kVyA6ngt8Yn4ZgpqRqYqFfXMIQIjJloLCkNnQG86FSTb8ZhteIgxzO8ViDlaibxwzUkbYlmIJjCrnCM1gC9DFMR2KzgmayzSIIPDIfJPcs4UMhiuTR0ECzGPLtyt88pIgs/C60ZUufA6Oz7IgxIagPJ/Y93v7yYVucvXxXp9KdsS8ykw1tCMOJViWxusjQFkQgT6FVT0sm0Jni+L+yk5+/f+vrRtHFmF41m/yyK1TkdbSKAHCEJiQqEMpmMsRI6ZKVgP5udscLL9x+o2S8/vhqrF6/evB+zY08eQA1rCt+tXHf4GsnRhSXhRbmH97evMTA0iqMYzJJlXq6u2wiS4X4KGbcfF7reLUSF667D5RrboAi1xAFRa+MKj12TI/b5pGD5SLmrZy1ehru+aDFzeBzsicPRBnaok7RAHwhhaPvtPC/RoeEwAMetz0TaQV9fvHnzgf/669d/ivGAnptJ5R8X1TE88gklNrU03M2RYNQFvh3FNJqNxcHQ5Avij6/dNt7VVIZ1BNqnXi8WWU4+hBRL6XYr65gDLFnNzUIahlvZmMdpweiYZNZeZrBT1Hqg41a/iTWk304QzbhthKlz/tEm5aSrtE9DW8yz9M0wxZOoT+2DhU7Mi97auNOoFwMkN0YaRuq7uXrmZJ475cbIU1QKJz9hmzD4MpC4oIl+EZIkqZpaa0vr7TZ5Kv4VcS6YDWKRhiU2yOWGvfsk38H6+9trRjF7OdRY835OoM/b0GpvsjwSNnSq3+6ywVkwOdYihiSdBuXIOjclcbrGEcHWbza0oFnNQY/trjm0trYNTzrwx7y0QuJQYj2MWJ+W1mgQhuxIkkEtZmuhP61MdGTRCMhQGZ2InNQ4/4/ZnpdJbsCQNzYnqWCvRC9tsPqhg5ySjKMdzAPab4uEiHQEaNclL2tOnHBy8RKpuprygXvxVlkS+ADlXZ+p3wKzuyTx0MvDTtOn6pa/V1oHnztywsHKyG34PccATTv3ElxxtS/CC0K/6bZgJZsU/HdJf798/+Fvb8/HiAy+evP6PT+fmGDPmK0le/pIiCDwCi7oBYbf7Zs5MQOKATvCH000xgjtkenbzeY5/tkZnawSsZhiyqTtZyLYzJkxxVTZTsIKUF/n6VOctdePxYue100q/7AJmnVD4hjJb8PGjZM46kkrzzI7R9Yrdp7dm5YeeUVGTIyhBMfVdwjqsJ4ZWqtboh3bSwpqeptpg3EXpLaiMbPcbGVk5lhCg80wrpWXmUlvUiz6erGnHKywNqbXRB77U+5AZ+rOPls0TCBV1DEkmTb8MkpGT8RttqTdjcPl8DI2x3WxI7ajmUVJFKln3u8a9ivksfWnHaygMbWB+kqFR8YlpL4vrovytvDAR3dJ4OMDV0Pn5oQU8ehaaBPGyPOpb1U3NfyAwakagGLXhOALSiT/nL1QPKJFF8NUkCHa2GiL2ThJ5Bln0iv4oje662oZKAPbTLH6G71oSh6hbX03T5xBIzUiwgSwzLA1tBeDtOqOU+a8Ek7vm6ASGQ8zkYMbv30e9bEMNTuBVGxuF76j9Rs/1o/Cj7cXH28nl4+ij/XjMH708T0+PPoj9ocGaDXcZWQfBFuO4SNE/hsbEeWh4iu4M7vwCXLTF7BqBpX4r552U2wyjmHOHfnFNn/mCmlMvRJ7V5xksq4VLSfhcARelYVJcabiILIJGHMZDOpwODOZGxjOpTPksRDQGGY//a0bxEw78mWYw5ohCU+X2/BfmcznfV69zUF4VVpW0oSMVt7+fzKuPS1q49peDtamWPlU6sGL4SK3GaIRcHwxhqC8VsO+Qh2Z7PRXdcSWTvK43tI7vCdIBHWodVKJPiwFoOAYFT+ubJkj22AOpIBF9gGKL9TYOjEe3Rxqp7blmKwfyyc4If/B1oIlDYAdelIdjudLgiXxVTwsHMBx+GjydfzkEX369xrhuFREj053J9E8wiAZ4ruqPkPpQbvNAwfVxYF9k8V97ne0jpsvwxKyXR/fP45Omq2joLVrhUZ9Qo0RzpPCeDbbLPW9muN55JMZOvSm6HXG6et+dLCXwzsRjuBW1qTdlekz22Ea3CmmSInZEVlCWsvBARC3XS7oPBj0vkoPKbAbKyrMYnd87Bd9tMFsqa6xJTUUVA+JW4g2m7rNwNc4LPGujBj9oQldRUerZ2MKlHAHi3TsH0yC3Py+9XxIIkHywIKPBq7/4KwetVTwQQPgccLUXwTBZeRjZizNL3Azx/pD17ZNqmsKqdXcxl+izo1cCEmdQ3v6VT0lcwSOP5iLbEKPVekeurPWeqB+EAg7ZldSDK536kHQPiNYb8QO3y+0VEOx9HgSeUlQn4c+1kjeUBtmy4zX9dlFpNiMGPfeiLD04BRT3Zrb87acwq/ErWHgUSi81F7hbdkW3XHko9O+SQ6m6tfZWmvB50cNvkugmVaA2Ty0nKXSce4s+VHbS2kZeS8gnQFsKicGEYd4JEiqMq60XR4kfYxNRbwzrOEacVdLFTbHWAfqvi7EQNviU/nq6T8Zv4tCUEe7H8JdWpbpERZjuxxWDvf4Yjb582X7TrQFSRhdSRVCu90SfD0Z0WXDEliLIuV53Nfluj3CuCzP0rAzgn+MPnnXIzLqlA8GIhkBTWl5YtG0WUi/3LHP8BDxgXk3XNCXzMxg104p9S0L5y5DeuUmSyTtxmLg73hPWo032AZU/ZiVxE0kWkEzoL6dI9nAyxIWKcrJjlIIwb3REHxEPR3ezZ+encgveyt+7z728819jDEMenzRgZfHMAknM0QIDJqtgvD7bfR3QA1ylGcEDV00BMn92WXnRApcxTmHL3i4ru3zYIyDnXaGLJ2xRyZAhjtH9+OWY8WyJ6AMavR1RaFM715BaKxn196NldjAGvcCKHbQi+a+pYhvZRO4po3qVCKLEMlEBNfhrdNNCjlAnL90j+mw+XMyHVa9rc/SNyCODOhUP67pVNjUdZqmXQvT6q97H/XqkpgaToc88VPdb5mxzIy8LKi+EyK7RhX/THnJ/ja5J+s1r+JOUgIleimjKQ8SuR1CVcwchNBWIYhea4km9pxt4f68HQkqsEUtDO1+9skWS3Bygx4LoWHgF0300bPmehsc1gYsTALyEGUiwDPT9WQ02VFiqx22SxQkUQ0I2eKarj2IIDVoSHeIkHKctIUOECQ42y69F4+O8io85uB0Ci4GZFLljj/EANmeXEO3INz0YwwnmtYpryBPd0zXMxIvEIUUGcoZmnh7TaF4+VIbe8hhh0V57QWL14BAzZbgs71vgZ5k4Hch+s9tis2MioiK7PY8iNFrYraVy4XBh3Va7igbRbDqlhJINcJqRZp7ME2+x7yOkEnvv1rn+3rjIWEatz4Uq9C+B41FaYMdeGtsTgiC+ITcuBJo5CUPxsVCjMged3OJMlunCzGG8rZnht4dv7oT+8MIviSwYpBZ7eOwbyiTz3oprhFS+52aYblkIV3kJhCSSiucTch3lLzNDQG70r8m1CYffqeHaGu4OskKdzXGCB7TgNhfwK2BY4PymkSdwTyHwkMwigybvRAUuw94Ebov9Ne/yNXfN6uIEt3lmopw4N0wjibbQKNdCGTeNfazRSMW5+K57E+g6UQ2Xz+3K3qojPPZS+ERyKawguHbipd3a11RutUE4cPjkP4amyc/vfnLj4vzvx4pdRrk2kiLul591E91eR4yaQee9o0C77bUZQixc7N8LI3+ZZVEv56H2ZYqtcNcCHsviawL8U4uB/GzC+vaXB6j5MJIA40RmNKkSVNO0jI4Zsyk08hze02FqFWau1wQ3ld71s6HEDWSisjhkK1zIkhl2KZjme8egYCzo8K4QveGDlvc61/otCGI2kLeb+i+oQ3G3Or2EqR3PPo3M+cnkBU2zXqt5BS0W9hHV5141VFf1Oss1RjWl4Ceh7+LVbjUJL5U64p5g1Po159rkKX2LOtxtp9gfe/GKiwmAULfcB+Y0PaKgrMvXQ0aqLPIY2vvvR3o9jS67QoArWYTJPFdc1sMJhVy5gIGQsVSb8WOM0vDQ5a9YsdLSvb42qk/0ZEYPQzGUfUeGN1L9iHcSl0nc0d3rqwFRSCaHzFmI69jv6SKwb+jZPD55L+Tyb8uOU889i0JHySXnumSIR5qyPvZhZPGy+RhcRv58PSUw24ydWO7sqmXMnvwRPcMHsX7QgKIR5lvD8NLG7LqUmCbCYG8M5yt56/R6LTttX6uJzFjW2URDc6d33HmjKViKsnpYkoeDtYh9wpOSVbUMUdZzZG9AsgNQ4998Y5md51tJzIi7W8GvJq+sWDLl39xCvHJVsIjAHWYDbiNF1m9MZrwe6COj3ROg4RhgTSJj4fygk7BtLygm7Co8UQkI/JDxL0VWKwTr3LcXwv9+5sIoyyOYtfZXdUqXgBmMkGV0oTQ9dyViWHAiRkwMIF5DPnAKpV7oyi8ze9QuAAes+SGJkACkbQlJVxdYKhUHjmmQtyl7sl3C3Hs3fg4nyPrXHBpLrzHz6urPRm9t/wmjLxmcZKmi8S8h6Pa/i4Bli6/CjCHhYNFXzRYY3B3394vDPwvhqhkD6xL44rA0MZlDapYkgf0jFcvTa6p9H/eVl/T67hTPist5ndUwvq3Mah0LGjv1Mjpg4zpy+evfjr/YdYtlzbV0ooCeoIapPCyW6nS5mBDKr3z3nwv6deAfxOEI55MfvsrEVLy017ph80ij3GOpRjhifq0/8xF4jZObaq92hpu/Ce0vzh/+QZX8dlQ0olNPUxoiu2e+TWFOLhjSmOsnwxY3SukvZfBboUzyTh347L2NyGOlm9ziTbfdaXgcPSNu3MA8ARgPyD2bOj7+MVKXhleK0odU9/dop7TRA5TTwTvWTrv/cyrz/Uzi1xAIb/pERwNcp71LD4ZAA4UOCK60YIj5nO4OHHIuZjZhd6l/Ldd2h0XgKnLR59Y7hpMH35ttYd/+pb8vpHYwptMG9yII7820OYyjxp3E2l/djYW2Zhz4eYQy/DdJ8gan669O+pHpOB+4f+qlhM+7DmsYxgJFOcJMlGEUWmR8T/gJgxxi/wyxBDOmPrB6IRKPMCpv988GvIfbtHGSqDYfWbtJX7sxVW+tubMWDFnrtwPMtgktffzOfEpenoCErzwNZCuLvEF8qVGDMv+wAAn+qb3/gbLtBPwUj+UxsnhVbhL6xnXUyMQaQfeNM2unk29ceOtnm6yfK2nS30N56/RE9z1r1ebKtHF9R40FdPoYbZ6NAIXFpwRWCxYzRcLghSLhbHT1BvK3PAVMgpN/g/oCgEU'))
PACKAGED_HOOK = '[Trigger]\nOperation = Install\nOperation = Upgrade\nType = Path\nTarget = usr/lib/modules/*/vmlinuz\n\n[Trigger]\nOperation = Install\nOperation = Upgrade\nType = Package\nTarget = windoesnot-tools\n\n[Action]\nDescription = Checking WinDoesNot boot filesystem before update...\nWhen = PreTransaction\nExec = /usr/bin/python3 /usr/lib/windoesnot/boot_entry_migration.py --preflight\nAbortOnFail\n'.encode()
SCRIPT = 'var/lib/windoesnot/migrations/bootstrap/boot_entry_migration.py'
HOOK = 'etc/pacman.d/hooks/00-windoesnot-boot-guard.hook'
TEMP_HOOK = PACKAGED_HOOK.replace(b'/usr/lib/windoesnot/boot_entry_migration.py', b'/' + SCRIPT.encode())


def same(path, content):
    return path.is_file() and not path.is_symlink() and path.read_bytes() == content


def atomic(path, content, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.windoesnot-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def run(root):
    root = Path(root).resolve()
    hook, script = root / HOOK, root / SCRIPT
    # Refuse every foreign override, including dangling symlinks, before migration.
    for path, expected in ((hook, TEMP_HOOK), (script, MIGRATION)):
        if (path.exists() or path.is_symlink()) and not same(path, expected):
            raise RuntimeError('Fremde oder geänderte Datei bleibt erhalten: ' + str(path))
    migration = types.ModuleType('boot_entry_migration')
    exec(compile(MIGRATION, SCRIPT, 'exec'), migration.__dict__)
    kind = migration.classify(root)
    if kind == 'systemd-boot-unavailable':
        raise RuntimeError('EFI-Partition auf /boot fehlt; vor dem Update einhängen.')
    if kind == 'not-applicable':
        print('Kein systemd-boot-Layout; keine Änderung erforderlich.')
        return
    migration.check_mount(migration.mount_info(root))
    migration.plan(root)
    # apply backs up retired entries before removal and repairs defaults first.
    migration.apply(root, set_default=migration.bootctl_set_default if root == Path('/') else None)
    installed = same(root / 'usr/share/libalpm/hooks/00-windoesnot-boot-guard.hook', PACKAGED_HOOK) and same(root / 'usr/lib/windoesnot/boot_entry_migration.py', MIGRATION)
    if installed:
        # An administrator may have modified the override: only our exact bytes are removed.
        if same(hook, TEMP_HOOK):
            hook.unlink()
        if same(script, MIGRATION):
            script.unlink()
        print('Paket-Guard vorhanden; eigene temporäre Dateien entfernt.')
    else:
        # Script first, then hook: an interrupted install never installs a broken guard.
        if not same(script, MIGRATION):
            atomic(script, MIGRATION, 0o755)
        if not same(hook, TEMP_HOOK):
            atomic(hook, TEMP_HOOK, 0o644)
        print('Migration abgeschlossen; temporärer Update-Guard aktiv.')


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='/')
    args = parser.parse_args(argv)
    try:
        run(args.root)
        return 0
    except Exception as exc:
        print('Bootstrap fehlgeschlagen: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
