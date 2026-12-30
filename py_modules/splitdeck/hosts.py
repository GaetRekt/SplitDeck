"""Names a game looks up, answered inside each player's sandbox only (``splitdeck_hosts``, 9 December 2026).

Some games find their multiplayer through a fixed host name: a GameSpy master server closed in 2014 (SWAT 4, S.T.A.L.K.E.R.,
Empire Earth), a publisher's lobby or master server, Photon's name servers. A read-only ``/etc/hosts`` in the sandbox
sends such names elsewhere without touching the game or the console:

- ``"console"``: this console, where a ``splitdeck_server`` (a replacement master server, for instance) runs: the
  loopback, or the gateway of the players' own networks with ``splitdeck_isolated_network``;
- ``"host"``: the first player's game, the one that hosts: the loopback, or the first player's own address;
- an IPv4 or IPv6 address: a replacement service elsewhere (a community master server, for instance).

A DeckLink guest sends both words to the host console. The local Photon server's names (``photon.NAME_SERVERS``) are
written in the same file. The console's own lines are kept, except those naming one of these names."""
from __future__ import annotations

import ipaddress
import os
import re
from pathlib import Path

FILE = 'session-hosts'
MAX_NAMES = 32
WORDS = ('console', 'host')
LOOPBACK = '127.0.0.1'
_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


def _name(value) -> str:
    if not isinstance(value, str): raise ValueError('splitdeck_hosts : nom d’hôte attendu')
    name = value.strip().rstrip('.').casefold()
    labels = name.split('.')
    if (not name or len(name) > 253 or len(labels) < 2 or name.endswith('.localhost')
            or not all(_LABEL.fullmatch(label) for label in labels)):
        raise ValueError(f'splitdeck_hosts : nom d’hôte invalide ({str(value)[:60]})')
    return name


def _target(value) -> str:
    if not isinstance(value, str): raise ValueError('splitdeck_hosts : adresse attendue')
    if value in WORDS: return value
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        raise ValueError(f'splitdeck_hosts : « console », « host » ou une adresse IP attendus ({value[:60]})') from None


def parse(value) -> dict[str, str]:
    """``{name: target}``, names in lower case, in the handler's order."""
    if value is None: return {}
    if not isinstance(value, dict) or len(value) > MAX_NAMES:
        raise ValueError(f'splitdeck_hosts : objet de {MAX_NAMES} noms au plus attendu')
    out: dict[str, str] = {}
    for name, target in value.items():
        key = _name(name)
        if key in out: raise ValueError(f'splitdeck_hosts : nom en double ({key})')
        out[key] = _target(target)
    return out


def resolve(names: dict[str, str], console: str, host: str) -> list[tuple[str, list[str]]]:
    """(address, names) lines, one per address, in the order the addresses first appear."""
    lines: dict[str, list[str]] = {}
    for name, target in names.items():
        address = console if target == 'console' else host if target == 'host' else target
        lines.setdefault(address, []).append(name)
    return list(lines.items())


def render(lines: list[tuple[str, list[str]]], system_hosts: Path = Path('/etc/hosts'), comment: str = 'SplitDeck') -> str:
    """The console's hosts file without its lines naming one of ours, then ours."""
    try:
        kept = Path(system_hosts).read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        kept = ['127.0.0.1 localhost', '::1 localhost']
    ours = {name for _, names in lines for name in names}
    kept = [line for line in kept if not ours & {word.casefold() for word in line.split('#', 1)[0].split()[1:]}]
    return '\n'.join([*kept, *(f"{address} {' '.join(names)} # {comment}" for address, names in lines), ''])


def write(data_dir: Path, lines: list[tuple[str, list[str]]], system_hosts: Path = Path('/etc/hosts'),
          comment: str = 'SplitDeck') -> Path:
    target = Path(data_dir) / FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(render(lines, system_hosts, comment), encoding='utf-8')
    os.replace(temporary, target)
    return target


def mounts(data_dir: Path) -> list[tuple[str, str]]:
    """(session hosts file, /etc/hosts): read-only, inside each player's sandbox only."""
    return [(str(Path(data_dir) / FILE), '/etc/hosts')]
