import os
import random
import secrets
import threading
import time
import uuid
from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room, leave_room

app = Flask(__name__, static_folder='static', template_folder='templates')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', secrets.token_hex(24))
socketio = SocketIO(app, cors_allowed_origins='*', async_mode='threading')

SIZE = 15
CENTER = (7, 7)

TILE_DISTRIBUTION = {
    'А': (11, 1), 'Б': (4, 2), 'В': (4, 2), 'Г': (4, 2), 'Ґ': (1, 4),
    'Д': (5, 2), 'Е': (8, 1), 'Є': (2, 3), 'Ж': (2, 5), 'З': (4, 2),
    'И': (6, 1), 'І': (8, 1), 'Ї': (1, 6), 'Й': (3, 2), 'К': (4, 2),
    'Л': (4, 2), 'М': (4, 2), 'Н': (4, 2), 'О': (9, 1), 'П': (4, 2),
    'Р': (4, 2), 'С': (4, 2), 'Т': (4, 2), 'У': (5, 2), 'Ф': (1, 8),
    'Х': (2, 5), 'Ц': (2, 5), 'Ч': (2, 5), 'Ш': (2, 5), 'Щ': (1, 8),
    'Ь': (3, 3), 'Ю': (1, 6), 'Я': (4, 2), '_': (2, 0)
}

PREMIUM_BOARD = {
    'TW': {(0,0),(0,7),(0,14),(7,0),(7,14),(14,0),(14,7),(14,14)},
    'DW': {(1,1),(2,2),(3,3),(4,4),(10,10),(11,11),(12,12),(13,13),
           (1,13),(2,12),(3,11),(4,10),(10,4),(11,3),(12,2),(13,1),(7,7)},
    'TL': {(1,5),(1,9),(5,1),(5,5),(5,9),(5,13),(9,1),(9,5),(9,9),(9,13),(13,5),(13,9)},
    'DL': {(0,3),(0,11),(2,6),(2,8),(3,0),(3,7),(3,14),(6,2),(6,6),(6,8),(6,12),
           (7,3),(7,11),(8,2),(8,6),(8,8),(8,12),(11,0),(11,7),(11,14),(12,6),(12,8),(14,3),(14,11)}
}

rooms = {}
rooms_lock = threading.RLock()


def make_bag():
    bag = []
    for letter, (count, points) in TILE_DISTRIBUTION.items():
        bag.extend([letter] * count)
    random.shuffle(bag)
    return bag


def load_words():
    path = os.path.join(app.root_path, 'ukrainian_words.txt')
    if not os.path.exists(path):
        return set()
    with open(path, 'r', encoding='utf-8') as f:
        return {line.strip().upper() for line in f if line.strip()}

WORDS = load_words()


def public_player(player):
    return {
        'id': player['id'], 'name': player['name'], 'score': player['score'],
        'rack': player['rack'], 'connected': player['connected']
    }


def public_state(room, spectator_id=None):
    return {
        'code': room['code'], 'status': room['status'], 'player_count': room['player_count'],
        'timer_minutes': room['timer_minutes'], 'board': room['board'],
        'players': [public_player(p) for p in room['players']],
        'turn': room['turn'], 'bag': len(room['bag']), 'passes': room['passes'],
        'last_move': room['last_move'], 'result': room['winner']
    }


def normalize_name(value):
    value = (value or 'Гравець').strip()
    return value[:24] or 'Гравець'


def get_premiums(r, c):
    for kind, cells in PREMIUM_BOARD.items():
        if (r, c) in cells:
            return kind
    return ''


def rack_add(room, player, count):
    for _ in range(count):
        if room['bag']:
            player['rack'].append(room['bag'].pop())


def game_over(room):
    room['status'] = 'finished'
    highest = max(p['score'] for p in room['players'])
    winners = [p['name'] for p in room['players'] if p['score'] == highest]
    room['winner'] = 'Нічия: ' + ', '.join(winners) if len(winners) > 1 else winners[0]


def is_connected_word(word):
    return True


def collect_words(board, placed):
    """Знаходить основне та перехресні слова без дублікатів."""
    if not placed:
        return []

    rows = {r for r, c in placed}
    cols = {c for r, c in placed}
    direction = 'H' if len(rows) == 1 else 'V'

    found = set()

    def read_word(r, c, dr, dc):
        while 0 <= r-dr < SIZE and 0 <= c-dc < SIZE and board[r-dr][c-dc]:
            r -= dr
            c -= dc
        cells = []
        while 0 <= r < SIZE and 0 <= c < SIZE and board[r][c]:
            cells.append((r, c, board[r][c]))
            r += dr
            c += dc
        if len(cells) >= 2:
            key = tuple((x, y) for x, y, _ in cells)
            return key, ''.join(letter for _, _, letter in cells)
        return None

    if len(rows) == 1:
        first = read_word(next(iter(rows)), min(cols), 0, 1)
        if first:
            found.add(first)
    else:
        first = read_word(min(rows), next(iter(cols)), 1, 0)
        if first:
            found.add(first)

    for r, c in placed:
        horizontal = read_word(r, c, 0, 1)
        vertical = read_word(r, c, 1, 0)
        if horizontal:
            found.add(horizontal)
        if vertical:
            found.add(vertical)

    result = []
    for key, word in found:
        result.append({'word': word, 'cells': list(key)})
    return result


def validate_placement(board, placed, first_move):
    if not placed:
        return 'Потрібно викласти хоча б одну фішку'

    rows = {r for r, c in placed}
    cols = {c for r, c in placed}

    if len(rows) > 1 and len(cols) > 1:
        return 'Усі фішки повинні лежати в одному рядку або стовпчику'

    sorted_cells = sorted(placed)
    if len(rows) == 1:
        cs = sorted(cols)
        r = next(iter(rows))
        if cs != list(range(cs[0], cs[-1] + 1)):
            return 'Фішки повинні стояти без розривів'
        for c in cs:
            if c == cs[0]:
                continue
            if not board[r][c]:
                pass
    else:
        rs = sorted(rows)
        c = next(iter(cols))
        if rs != list(range(rs[0], rs[-1] + 1)):
            return 'Фішки повинні стояти без розривів'

    if first_move:
        if not any((r, c) == CENTER for r, c in placed):
            return 'Перше слово має проходити через центральну клітинку'
    else:
        if not any(
            0 <= rr < SIZE and 0 <= cc < SIZE and board[rr][cc]
            for r, c in placed
            for rr, cc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1))
            if (rr, cc) not in placed
        ):
            return 'Нові слова повинні з’єднуватися з полем'

    return None


def score_words(board_before, board_after, words, placed):
    details = []
    total = 0
    placed_set = set(placed)

    for item in words:
        base = 0
        word_multiplier = 1
        cell_details = []
        for r, c in item['cells']:
            letter = board_after[r][c]
            letter_value = TILE_DISTRIBUTION.get(letter, ('', 0))[1] if letter != '_' else 0
            if (r, c) in placed_set:
                premium = get_premiums(r, c)
                if premium == 'DL':
                    letter_value *= 2
                elif premium == 'TL':
                    letter_value *= 3
                elif premium == 'DW':
                    word_multiplier *= 2
                elif premium == 'TW':
                    word_multiplier *= 3
            base += letter_value
            cell_details.append({'r': r, 'c': c, 'letter': letter, 'value': letter_value})
        points = base * word_multiplier
        total += points
        details.append({'word': item['word'], 'points': points, 'cells': cell_details})

    if len(placed) == 7:
        total += 50
        details.append({'word': 'БОНУС ЗА 7 ФІШОК', 'points': 50, 'cells': []})
    return total, details


@app.route('/')
def index():
    return render_template('index.html')


@socketio.on('connect')
def on_connect():
    emit('connected', {'session_id': request.sid})


@socketio.on('create_room')
def create_room(data):
    code = secrets.token_urlsafe(4).upper().replace('-', '').replace('_', '')[:6]
    while code in rooms:
        code = secrets.token_urlsafe(4).upper().replace('-', '').replace('_', '')[:6]

    player_count = 4 if int(data.get('player_count', 2)) == 4 else 2
    timer_minutes = 0 if data.get('timer') == 'none' else max(1, min(60, int(data.get('timer_minutes', 10))))
    sid = request.sid
    room = {
        'code': code, 'player_count': player_count, 'timer_minutes': timer_minutes,
        'players': [{'id': sid, 'name': normalize_name(data.get('name')), 'rack': [], 'score': 0, 'connected': True}],
        'board': [[None for _ in range(SIZE)] for _ in range(SIZE)],
        'turn': 0, 'bag': make_bag(), 'passes': 0, 'status': 'waiting', 'last_move': None, 'winner': None
    }
    rack_add(room, room['players'][0], 7)
    rooms[code] = room
    join_room(code)
    emit('room_created', {'code': code, 'session_id': sid})
    emit('state', public_state(room), to=code)


@socketio.on('join_room')
def join_room_event(data):
    code = str(data.get('code', '')).upper().strip()
    room = rooms.get(code)
    if not room:
        emit('error', {'message': 'Кімнату не знайдено'})
        return
    if room['status'] == 'waiting' and len(room['players']) < room['player_count']:
        sid = request.sid
        existing = next((p for p in room['players'] if p['id'] == sid), None)
        if not existing:
            player = {'id': sid, 'name': normalize_name(data.get('name')), 'rack': [], 'score': 0, 'connected': True}
            rack_add(room, player, 7)
            room['players'].append(player)
        join_room(code)
        if len(room['players']) == room['player_count']:
            room['status'] = 'playing'
        emit('room_joined', {'code': code, 'session_id': sid})
        emit('state', public_state(room), to=code)
    else:
        emit('error', {'message': 'Кімнату неможливо приєднатися зараз'})


@socketio.on('disconnect')
def on_disconnect():
    sid = request.sid
    for room in rooms.values():
        for player in room['players']:
            if player['id'] == sid:
                player['connected'] = False
                emit('state', public_state(room), to=room['code'])


@socketio.on('submit_move')
def submit_move(data):
    code = str(data.get('code', '')).upper()
    placed = data.get('placed', [])
    room = rooms.get(code)
    if not room:
        emit('error', {'message': 'Кімнату не знайдено'}); return
    sid = request.sid
    turn_index = room['turn']
    if turn_index >= len(room['players']) or room['players'][turn_index]['id'] != sid:
        emit('error', {'message': 'Зараз не ваш хід'}); return
    if room['status'] != 'playing':
        emit('error', {'message': 'Партія ще не розпочалась'}); return

    player = room['players'][turn_index]
    placed_set = set()
    for item in placed:
        r, c = int(item['r']), int(item['c'])
        letter = str(item['letter']).upper()
        if not (0 <= r < SIZE and 0 <= c < SIZE):
            emit('error', {'message': 'Неприпустима клітинка'}); return
        if room['board'][r][c] is not None:
            emit('error', {'message': 'Клітинка зайнята'}); return
        if letter not in player['rack']:
            emit('error', {'message': 'Літера відсутня на підставці'}); return
        placed_set.add((r, c))

    board_copy = [row[:] for row in room['board']]
    for item in placed:
        board_copy[int(item['r'])][int(item['c'])] = str(item['letter']).upper()

    first_move = all(cell is None for row in room['board'] for cell in row)
    error = validate_placement(board_copy, placed_set, first_move)
    if error:
        emit('error', {'message': error}); return

    words = collect_words(board_copy, placed_set)
    if not words:
        emit('error', {'message': 'Не утворено жодного слова'}); return

    invalid = [w['word'] for w in words if w['word'] not blank and w['word'] not in WORDS]
    if invalid:
        emit('error', {'message': 'Слова відсутні в словнику: ' + ', '.join(invalid)}); return

    room['board'] = board_copy
    for item in placed:
        letter = str(item['letter']).upper()
        player['rack'].remove(letter)

    points, details = score_words(room['board'], board_copy, words, placed_set)
    player['score'] += points
    rack_add(room, player, len(placed))
    room['passes'] = 0
    room['last_move'] = {'player': player['name'], 'points': points, 'details': details}
    room['turn'] = (room['turn'] + 1) % len(room['players'])

    if not room['bag'] and not player['rack']:
        game_over(room)

    emit('move_result', room['last_move'], to=sid)
    emit('state', public_state(room), to=code)


@socketio.on('pass_turn')
def pass_turn(data):
    code = str(data.get('code', '')).upper()
    room = rooms.get(code)
    if not room:
        emit('error', {'message': 'Кімнату не знайдено'}); return
    if room['status'] != 'playing':
        emit('error', {'message': 'Партія не розпочата'}); return
    sid = request.sid
    if room['players'][room['turn']]['id'] != sid:
        emit('error', {'message': 'Зараз не ваш хід'}); return
    room['passes'] += 1
    room['last_move'] = {'player': room['players'][room['turn']]['name'], 'points': 0, 'details': [{'word': 'Пропуск ходу', 'points': 0, 'cells': []}]}
    room['turn'] = (room['turn'] + 1) % len(room['players'])
    if room['passes'] >= len(room['players']) * 2:
        game_over(room)
    emit('state', public_state(room), to=code)


@socketio.on('exchange_letters')
def exchange_letters(data):
    code = str(data.get('code', '')).upper()
    letters = data.get('letters', [])
    room = rooms.get(code)
    if not room:
        emit('error', {'message': 'Кімнату не знайдено'}); return
    sid = request.sid
    if room['status'] != 'playing':
        emit('error', {'message': 'Партія не розпочата'}); return
    if room['players'][room['turn']]['id'] != sid:
        emit('error', {'message': 'Зараз не ваш хід'}); return
    if len(letters) == 0 or len(letters) > len(room['bag']):
        emit('error', {'message': 'Неможливо обміняти літери'}); return

    player = room['players'][room['turn']]
    for letter in letters:
        if letter not in player['rack']:
            emit('error', {'message': 'Одна з літер відсутня на підставці'}); return
    for letter in letters:
        player['rack'].remove(letter)
        room['bag'].append(letter)
    random.shuffle(room['bag'])
    rack_add(room, player, len(letters))
    room['passes'] = 0
    room['last_move'] = {'player': player['name'], 'points': 0, 'details': [{'word': 'Обмін літерами', 'points': 0, 'cells': []}]}
    room['turn'] = (room['turn'] + 1) % len(room['players'])
    emit('state', public_state(room), to=code)


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    socketio.run(app, host='0.0.0.0', port=port, allow_unsafe_werkzeug=True)
