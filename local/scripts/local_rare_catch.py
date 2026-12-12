"""Offline rare-catch settlement simulator with its own SQLite save."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import sys


APPLICATION_ID = 0x52434631
CAPACITY = 2
SPECIES = {'mist-ray': '雾脊鳐', 'ember-sturgeon': '烬纹鲟'}
SCHEMA = '''
CREATE TABLE catches (
    id INTEGER PRIMARY KEY,
    species TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('hooked','escaped','pending','kept','exchanged'))
)
'''


class SettlementError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@contextmanager
def transaction(path: Path, *, write: bool):
    mode = 'rwc' if write else 'ro'
    with closing(sqlite3.connect(f'{path.resolve().as_uri()}?mode={mode}', uri=True)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            app_id = db.execute('PRAGMA application_id').fetchone()[0]
            if not app_id and write and not db.execute('SELECT 1 FROM sqlite_master').fetchone():
                db.execute(SCHEMA)
                db.execute(f'PRAGMA application_id = {APPLICATION_ID}')
                db.execute('PRAGMA user_version = 1')
            elif app_id != APPLICATION_ID or db.execute('PRAGMA user_version').fetchone()[0] != 1:
                raise SettlementError('wrong_save', '请选择此工具创建的存档，或为新存档指定一个新文件。')
            yield db


def hook(db: sqlite3.Connection, species: str) -> dict:
    cursor = db.execute('INSERT INTO catches (species, state) VALUES (?, ?)', (species, 'hooked'))
    return {'id': cursor.lastrowid, 'fish': SPECIES[species], 'state': 'hooked', 'message': '测试鱼已上钩。'}


def settle(db: sqlite3.Connection, catch_id: int, action: str) -> dict:
    row = db.execute('SELECT species, state FROM catches WHERE id = ?', (catch_id,)).fetchone()
    if row is None:
        raise SettlementError('unknown_catch', '找不到这条鱼。请用 status 核对记录编号。')
    state = row['state']
    source, target, message = {
        'land': ('hooked', 'pending', '已上岸，可选择入缸或兑换。'),
        'escape': ('hooked', 'escaped', '鱼已脱钩。'),
        'keep': ('pending', 'kept', '鱼已放入专用水族箱。'),
        'exchange': ('pending', 'exchanged', '已兑换 1 枚本地纪念章。'),
    }[action]
    receipt = {'id': catch_id, 'fish': SPECIES[row['species']], 'state': target}
    if state == target:
        return {**receipt, 'already_applied': True, 'message': '这一步已保存。'}
    if state != source:
        error = 'landing_required' if state == 'hooked' else 'invalid_transition'
        hint = ('鱼还在上钩状态。请先模拟上岸，再选择奖励。' if error == 'landing_required'
                else '当前状态不能执行这一步。请用 status 查看这条鱼。')
        raise SettlementError(error, hint)
    if target == 'kept' and count_kept(db) >= CAPACITY:
        raise SettlementError('tank_full', '专用水族箱已满。鱼仍待领奖，可以选择兑换。')
    db.execute('UPDATE catches SET state = ? WHERE id = ?', (target, catch_id))
    return {**receipt, 'already_applied': False, 'message': message}


def count_kept(db: sqlite3.Connection) -> int:
    return db.execute("SELECT COUNT(*) FROM catches WHERE state = 'kept'").fetchone()[0]


def status(db: sqlite3.Connection) -> dict:
    catches = [
        {'id': row['id'], 'fish': SPECIES[row['species']], 'state': row['state']}
        for row in db.execute('SELECT * FROM catches ORDER BY id')
    ]
    tank = [row for row in catches if row['state'] == 'kept']
    return {
        'landed': sum(row['state'] in {'pending', 'kept', 'exchanged'} for row in catches),
        'pending_rewards': [row['id'] for row in catches if row['state'] == 'pending'],
        'tank': {'capacity': CAPACITY, 'fish': tank},
        'keepsakes': sum(row['state'] == 'exchanged' for row in catches),
        'catches': catches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='稀有鱼结算模拟。各命令共用同一个本地 SQLite 存档。')
    parser.add_argument('--db', required=True, type=Path, help='测试存档路径')
    commands = parser.add_subparsers(dest='command', required=True)
    hooks = commands.add_parser('hook', help='上钩一条自定义测试鱼')
    hooks.add_argument('--species', choices=SPECIES, default='mist-ray', help='mist-ray 雾脊鳐，ember-sturgeon 烬纹鲟')
    for command, help_text in (
        ('land', '模拟成功上岸'), ('escape', '模拟脱钩'),
        ('keep', '将待领奖的鱼放入专用缸'), ('exchange', '将待领奖的鱼兑换为本地纪念章'),
    ):
        step = commands.add_parser(command, help=help_text)
        step.add_argument('id', type=int, help='hook 返回的记录编号')
    commands.add_parser('status', help='从存档读取上岸、待领奖和入缸状态')
    args = parser.parse_args()
    try:
        with transaction(args.db, write=args.command != 'status') as db:
            if args.command == 'status':
                data = status(db)
            elif args.command == 'hook':
                data = hook(db, args.species)
            else:
                data = settle(db, args.id, args.command)
    except SettlementError as exc:
        print(json.dumps({'ok': False, 'error': exc.code, 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except sqlite3.Error as exc:
        print(json.dumps({'ok': False, 'error': 'save_error', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 3
    print(json.dumps({'ok': True, **data}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
