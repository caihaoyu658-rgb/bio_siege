"""本机临时数据库、两个独立 HTTP 入口和真实 WebSocket 的联调回归。"""
import asyncio
import copy
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import Config, GameServer, Store, build_app, build_editor
from game.store import Problem, chances, owned
from game.validation import validate


class AccountsLive(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / 'test.sqlite3'
        await self.start()
        self.creds = dict(username='测试ABC', password='有效密码-12345', nickname='同名')
        self.a = await self.post('register', self.creds)
        self.pid = self.a['profile']['playerId']

    async def start(self):
        self.store = Store(Config(), self.file)
        self.game = GameServer(self.store.cfg)
        self.client = TestClient(TestServer(build_app(self.game, self.store)))
        self.editor = TestClient(TestServer(build_editor(self.game)))
        for c in (self.client, self.editor):
            self.addAsyncCleanup(c.close)
            await c.start_server()
        self.headers = {'Origin': str(self.editor.make_url('/')).rstrip('/'), 'X-Bio-Editor': 'local'}

    async def post(self, action, data, account=None, status=200, editor=False):
        headers = self.headers if editor else {'Authorization': 'Bearer ' + account['token']} if account else {}
        resp = await (self.editor if editor else self.client).post('/api/' + action, json=data, headers=headers)
        body = await resp.json()
        self.assertEqual(resp.status, status, body.get('error'))
        return body

    async def join(self, account, expected='welcome', **kwargs):
        ws = await self.client.ws_connect('/ws')
        self.addAsyncCleanup(ws.close)
        await ws.send_json({'t': 'hello', 'map': 'warehouse', 'token': account.get('token'), **kwargs})
        msg = await asyncio.wait_for(ws.receive_json(), 2)
        self.assertEqual(msg['t'], expected, msg.get('text'))
        return ws, msg

    async def wait(self, cond):
        for _ in range(100):
            if cond():
                return
            await asyncio.sleep(.02)
        self.fail('状态变化超时')

    async def test_identity_persistence_and_isolation(self):
        p = self.a['profile']
        self.assertEqual((p['weapons'], p['loadout']), (['rifle', 'pistol', 'knife'],) * 2)
        self.assertEqual(p['heroes'], ['guardian', 'dash', 'falcon'])
        self.assertEqual(p['ownedSkins'], [])
        self.assertTrue((await (await self.client.get('/api/info')).json())['accountRequired'])
        await self.post('register', {**self.creds, 'username': '测试abc'}, status=409)
        await self.post('login', {**self.creds, 'password': 'wrong-pass'}, status=401)
        b = await self.post('register', {**self.creds, 'username': '其他玩家'})
        self.assertNotEqual(b['profile']['playerId'], self.pid)
        self.assertEqual(b['profile']['nickname'], p['nickname'])
        self.store.reward(self.pid, 'match1', 50, 10, {'mode': 'infection'})
        self.store.reward(self.pid, 'match1', 50, 10, {'mode': 'infection'})
        await self.post('equip', {'nickname': '新昵称', 'zclass': 'hook', 'human': 'scout'}, self.a)
        await self.editor.close()
        await self.client.close()
        await self.start()
        restored = await self.post('login', self.creds)
        q = restored['profile']
        self.assertEqual((q['playerId'], q['nickname'], q['coins'], q['points'], q['zclass'], q['human']),
                         (self.pid, '新昵称', 50, 10, 'hook', 'scout'))
        self.assertEqual(self.store.profile_for_token(b['token'])['coins'], 0)
        await self.post('logout', {}, restored)
        self.assertIsNone(self.store.profile_for_token(restored['token']))
        self.assertIsNotNone(self.store.profile_for_token(self.a['token']))

    async def test_inventory_session_resume_and_exit(self):
        await self.join({}, 'err')
        await self.join({'token': 'invalid'}, 'err')
        await self.post('equip', {'loadout': ['yanlong', 'pistol', 'knife']}, self.a, status=400)
        await self.post('equip', {'skins': {'rifle': 'rifle_1'}}, self.a, status=400)
        await self.post('equip', {'zclass': 'invalid'}, self.a, status=400)
        await self.post('equip', {'human': 'rescue', 'zclass': 'brute'}, self.a)
        second = await self.post('login', self.creds)
        ws, w = await self.join(self.a, action='create', fill=6, name='冒名', loadout=['yanlong', 'heavy', 'knife'],
                                heroes=['overdrive'], skins={'rifle': 'rifle_1'}, zclass='hook')
        self.assertEqual(w['loadout'], ['rifle', 'pistol', 'knife'])
        self.assertNotIn('overdrive', w['ownedHeroes'])
        info = w['players'][0]
        self.assertEqual((info['playerId'], info['name'], info['zc'], info['human'], info['skins']),
                         (str(self.pid), '同名', 'brute', 'rescue', {}))
        self.assertFalse(set(info) & {'coins', 'points', 'username', 'token', 'password'})
        await self.join(second, 'err', action='quick')
        room = self.game.rooms[w['room']['code']]
        await ws.send_json({'t': 'start'})
        await self.wait(lambda: room.state == 'prep')
        p = room.players[w['id']]
        p.hp = 14
        p.score = 9
        await ws.close()
        await self.wait(lambda: self.pid in self.game.reserved)
        preview = dict(action='join', code=room.code, previewActive=True)
        await self.join({}, 'err', **preview)
        await self.join(second, 'roomPreview', **preview)
        self.assertIs(self.game.reserved[self.pid][1], p)
        resumed, welcome = await self.join(second, reconnect=True)
        self.assertIs(room.players[welcome['id']], p)
        self.assertEqual((p.hp, p.score), (14, 9))
        self.assertNotIn(self.pid, self.game.reserved)
        await resumed.send_json({'t': 'leave'})
        await self.wait(lambda: w['room']['code'] not in self.game.rooms)
        await resumed.close()
        self.assertNotIn(self.pid, self.game.reserved)
        await self.join(second, 'err', reconnect=True)

    async def test_purchase_draw_and_admin_repair(self):
        purchase = dict(item='smg', requestId='buy1', version=1, price=0)
        await self.post('buy', purchase, self.a, 400)
        self.store.reward(self.pid, 'start', 100000, 1000, {})
        await self.post('buy', {**purchase, 'item': 'smg_1'}, self.a, 400)
        await self.post('buy', {**purchase, 'item': 'yanlong'}, self.a, 400)
        a, b = await asyncio.gather(*[self.post('buy', purchase, self.a) for _ in range(2)])
        self.assertEqual(a['profile'], b['profile'])
        await self.post('buy', {**purchase, 'item': 'smg_1'}, self.a, 409)
        self.assertEqual(a['profile']['coins'], 100000-self.store.cfg.economy['items']['smg']['price'])
        await self.post('buy', {**purchase, 'requestId': 'dup'}, self.a, 400)
        await self.post('buy', {**purchase, 'item': 'smg_1', 'requestId': 'skin1'}, self.a)
        await self.post('equip', {'skins': {'rifle': 'smg_1'}}, self.a, 400)
        equip = await self.post('equip', {'loadout': ['smg', 'pistol', 'knife'], 'skins': {'smg': 'smg_1'}}, self.a)
        profile = equip['profile']
        change = dict(revision=profile['revision'], inventory=list(owned(profile)-{'smg'}))
        result = await self.post('users/'+str(self.pid), change, editor=True)
        self.assertEqual(result['profile']['loadout'][0], 'rifle')
        self.assertFalse(result['profile']['skins'])
        self.assertIn('smg_1', result['profile']['ownedSkins'])
        await self.post('users/'+str(self.pid), change, status=409, editor=True)
        draw = dict(pool='dragon', count=8, requestId='draw1', version=1)
        await self.post('draw', {**draw, 'count': 9}, self.a, 400)
        first = await self.post('draw', draw, self.a)
        retry = await self.post('draw', draw, self.a)
        await self.post('draw', {**draw,'count':1}, self.a, 409)
        self.assertEqual(first['prizes'], retry['prizes'])
        self.assertEqual(set(first['prizes']), set(self.store.cfg.economy['pools']['dragon']['weights']))
        await self.post('draw', {**draw,'requestId':'draw2','count':1}, self.a, 400)
        self.assertEqual(self.store.profile(self.pid)['points'], 1000 - 8*60)

    async def test_complete_catalog_purchase_and_reselect(self):
        self.store.reward(self.pid, 'outfit-trial', 500000, 500000, {})
        catalog = self.store.cfg.economy
        # 只授予奖池限定的英雄装备本体，每个额外涂装都要实际购买。
        p = self.store.profile(self.pid)
        self.store.edit_player(self.pid, dict(revision=p['revision'],
            inventory=sorted(owned(p) | {'yanlong', 'tianlong', 'leilong', 'chilong', 'longya'})))
        skins = {}
        bought = []
        for wid in self.store.cfg.weapon_order:
            if wid not in self.store.profile(self.pid)['weapons']:
                await self.post('buy', dict(item=wid, version=1, requestId='get-'+wid), self.a)
                bought.append(wid)
            picks = [k for k, v in catalog['items'].items() if v.get('weapon') == wid]
            self.assertEqual(len(picks), 2)
            for item in picks:
                await self.post('buy', dict(item=item, version=1, requestId='get-'+item), self.a)
                bought.append(item)
                skins[wid] = item
                gear = self.store.profile(self.pid)['loadout']
                slot = next(i for i, ids in enumerate(self.store.cfg.slots) if wid in ids)
                gear[slot] = wid
                result = await self.post('equip', dict(loadout=gear, skins=skins), self.a)
                self.assertEqual(result['profile']['skins'], skins)
                self.assertEqual(result['profile']['loadout'][slot], wid)
        p = self.store.profile(self.pid)
        self.assertEqual((len(p['weapons']), len(p['ownedSkins']), len(bought)), (17, 34, 43))
        for currency in ['coins','points']:
            total = sum(catalog['items'][key]['price'] for key in bought
                        if catalog['items'][key]['currency'] == currency)
            self.assertEqual(p[currency], 500000-total)
        self.assertFalse(chances(catalog, catalog['pools']['dragon'], owned(p)))
        self.assertFalse(chances(catalog, catalog['pools']['dragonkin'], owned(p)))
        self.assertFalse(chances(catalog, catalog['pools']['frontline'], owned(p)))
        _ws, welcome = await self.join(self.a)
        entrant = next(p for p in welcome['players'] if p['id'] == welcome['id'])
        self.assertEqual(entrant['skins'], skins)
        self.assertEqual(welcome['loadout'], p['loadout'])

    async def test_sixteen_sessions_and_final_disconnect(self):
        # 独立登录和 WS 连接。同名账号考查榜单、断线、奖励均按公开 ID 归属。
        accounts = [self.a]
        for i in range(1,16):
            accounts.append(await self.post('register', {**self.creds, 'username': f'联机检验{i}'}))
        host, first = await self.join(self.a, action='create', mode='infection',
                                      fill=16, capacity=16, rounds=5)
        room = self.game.rooms[first['room']['code']]
        players = [(host, first)]
        for acct in accounts[1:]:
            players.append(await self.join(acct, action='join', code=room.code))
        self.assertEqual(room.real_count(), 16)
        self.assertEqual(len({p.player_id for p in room.players.values()}), 16)
        self.assertEqual(len({p.name for p in room.players.values()}), 1)
        await host.send_json({'t':'start'})
        await self.wait(lambda: room.state == 'prep')
        account_b = accounts[1]
        uid = account_b['profile']['playerId']
        for n, winner in enumerate(('human','zombie','zombie','human','human'),1):
            self.assertEqual(room.round_no,n)
            # 跳过等待和战斗，固定计分顺序。其余流程使用实际发奖、存档和消息分发。
            room._start_playing()
            self.assertEqual(room.start_count,16)
            for idx, (_, welcome) in enumerate(players):
                room.award(room.players[welcome['id']], 'damage', 16-idx)
            if n == 2:
                new = copy.deepcopy(self.game.cfg.snapshot())
                new['rules']['match']['rewards']['5']['ranks'][1]['coins'] = 1234
                await self.post('publish', {'base':1,'config':new}, editor=True)
                self.assertEqual(self.game.cfg.version, 2)
            if n == 5:
                await players[1][0].close()
                await self.wait(lambda: uid in self.game.reserved)
            self.assertEqual(room.cfg.version,1)
            room._end_round(winner)
            # 同一小局二次触发终场不会重复记胜、重复发钱。
            room._end_round(winner)
            if n < 5:
                self.assertFalse(room.finished)
                room._start_prep()
        self.assertEqual(dict(room.wins), {'human':3, 'zombie':2})
        self.assertTrue(room.finished)
        ws, returned = await self.join(account_b,reconnect=True)
        self.assertEqual(returned['id'],players[1][1]['id'])
        report = None
        for _ in range(6):
            msg = await asyncio.wait_for(ws.receive_json(),2)
            if msg['t']=='result':
                report = msg
                break
        self.assertIsNotNone(report)
        self.assertTrue(report['final'])
        self.assertEqual((report['rank'], report['played'], len(report['board'])),(2,5,16))
        self.assertEqual(report['balance'],dict(coins=500,points=24))
        for idx, acct in enumerate(accounts):
            pid=acct['profile']['playerId']
            self.assertEqual(sum(row['kind']=='reward' for row in self.store.history(pid)),6)
            self.assertEqual(room.reports[str(pid)]['rank'],idx+1)
            self.assertEqual(room.reports[str(pid)]['board'][idx]['playerId'],str(pid))
        room.state_ends=0
        await self.wait(lambda: room.state == 'waiting')
        await host.send_json({'t':'start'})
        await self.wait(lambda: room.state == 'prep')
        self.assertEqual((room.cfg.version,room.round_no),(2,1))
        self.assertEqual(room.rules['match']['rewards']['5']['ranks'][1]['coins'],1234)
        for sock,_ in players:
            if not sock.closed:
                await sock.send_json({'t':'leave'})
        await ws.send_json({'t':'leave'})
        await self.wait(lambda: room.code not in self.game.rooms)

    async def test_editor_origin_snapshot_and_version(self):
        self.assertEqual((await self.client.get('/api/config')).status, 404)
        self.assertEqual((await self.editor.post('/api/publish', json={})).status, 403)
        self.assertEqual((await self.editor.get('/api/config', headers={'Host':'not-local.test'})).status, 403)
        self.assertEqual((await self.editor.get('/api/config', headers={'X-Forwarded-For':'192.168.1.3'})).status, 403)
        self.assertEqual((await self.editor.post('/api/publish', json={}, headers={
            **self.headers, 'Origin':'http://other.example'})).status, 403)
        old = self.game.cfg
        data = copy.deepcopy(old.snapshot())
        data['weapons']['weapons']['rifle']['damage'] += 30
        data['economy']['items']['smg']['price'] += 400
        req = {'base':1, 'config':data}
        resp = await self.post('publish', req, editor=True)
        self.assertEqual(resp['version'], 2)
        self.assertEqual(old.get_latest().version, 2)
        self.assertEqual(old.weapons['rifle']['damage']+30, self.game.cfg.weapons['rifle']['damage'])
        await self.post('publish', req, status=409, editor=True)
        await self.post('buy', dict(requestId='v1',version=1,item='smg'), self.a, 409)
        trial = await self.post('trial', dict(config=data,mode='infection',rounds=5,rank=2,
                                            played=2,completed=4), editor=True)
        self.assertEqual((trial['totalCoins'],trial['totalPoints']), (240,12))
        sample = dict(config=data,mode='infection',rounds=5,completed=4,board=[
            dict(score=10,bot=False,played=0),dict(score=888,bot=True,played=4),
            dict(score=15,bot=False,played=2),dict(score=15,bot=False,played=4)])
        result = await self.post('trial',sample,editor=True)
        self.assertEqual([v['rank'] for v in result['board']], [1,2,2,4])
        self.assertIsNone(result['board'][0]['reward'])
        self.assertEqual([v['reward']['totalCoins'] for v in result['board'][1:]], [240,480,0])
        await self.post('trial',{**sample,'board':[True]},status=400,editor=True)
        self.assertEqual(self.store.profile(self.pid)['coins'], 0)
        self.store.reward(self.pid, 'kept', 200, 90, {})
        await self.editor.close()
        await self.client.close()
        await self.start()
        self.assertEqual(self.game.cfg.version, 2)
        self.assertEqual(self.game.cfg.snapshot(), data)
        self.assertEqual(self.store.defaults, old.snapshot())
        await self.post('publish', {'base':2,'config':old.snapshot()}, editor=True)
        self.assertEqual(self.game.cfg.version, 3)
        self.assertEqual(self.store.profile(self.pid)['coins'], 200)

    async def test_legacy_falcon_grant_once_and_respect_admin_removal(self):
        from game.store import encode
        old = copy.deepcopy(self.store.cfg.snapshot())
        del old['rules']['heroes']['classes']['falcon'], old['economy']['items']['falcon']
        old['economy']['starter'].remove('falcon')
        before = copy.deepcopy(self.a['profile'])
        before['heroes'].remove('falcon')
        with self.store.db:
            self.store.db.execute('UPDATE versions SET data=? WHERE id=1', (encode(old),))
            self.store.db.execute('UPDATE accounts SET profile=? WHERE id=1', (encode(before),))
        await self.editor.close()
        await self.client.close()
        await self.start()
        upgraded = self.store.profile_for_token(self.a['token'])
        self.assertEqual(upgraded, {**self.a['profile'], 'revision': before['revision']+1})
        self.assertEqual(self.store.history(self.pid)[0]['details']['prizes'], ['falcon'])
        self.assertEqual(self.store.version(1), self.store.defaults)
        self.assertIn('falcon', self.store.new_profile('新人')['heroes'])
        after = self.store.edit_player(self.pid, dict(revision=upgraded['revision'], inventory=sorted(owned(before))))
        self.assertNotIn('falcon', after['heroes'])
        await self.editor.close()
        await self.client.close()
        await self.start()
        self.assertEqual(self.store.profile(self.pid), after)

    async def test_legacy_bonus_config_publish_reopen_and_rollback(self):
        legacy = copy.deepcopy(self.game.cfg.snapshot())
        for item in legacy['economy']['pools'].pop('dragonkin')['weights']:
            del legacy['economy']['items'][item]
            if item in legacy['weapons']['weapons']:
                del legacy['weapons']['weapons'][item]
                legacy['weapons']['order'].remove(item)
        legacy['economy']['pools']['dragon']['price'] = 45
        for spec in legacy['weapons']['weapons'].values():
            spec.pop('bioBonus', None)
        del legacy['rules']['bulletBonus']['perInfection']
        legacy['rules']['bulletBonus']['cap'] = 300
        heroes = legacy['rules']['heroes']
        del heroes['classes']['falcon'], legacy['economy']['items']['falcon']
        legacy['economy']['starter'].remove('falcon')
        heroes['refill'] = True
        for row in heroes['classes'].values():
            row.update(bonus=15, meleeMul=1)
        heroes['classes']['dash']['meleeMul'] = .67
        heroes['classes']['overdrive']['ability']['bonus'] = 50
        from game.store import encode
        with self.store.db:
            self.store.db.execute('UPDATE versions SET data=? WHERE id=1', (encode(legacy),))
        await self.editor.close()
        await self.client.close()
        await self.start()
        await self.post('validate', {'config':legacy}, editor=True)
        v1 = await (await self.editor.get('/api/versions/1')).json()
        self.assertEqual(v1,self.store.cfg.snapshot())
        migrated = v1['rules']['heroes']
        self.assertNotIn('refill', migrated)
        self.assertEqual(migrated['classes']['guardian']['meleeMul'], 1.12)
        self.assertEqual(migrated['classes']['dash']['meleeMul'], .67)
        self.assertEqual(migrated['classes']['overdrive']['ability']['bonus'], 35)
        self.assertEqual(self.store.db.execute('SELECT data FROM versions WHERE id=1').fetchone()[0],
                         encode(legacy))
        self.assertEqual(v1['rules']['bulletBonus'], dict(perKill=30,perInfection=30,cap=300))
        weapons=v1['weapons']['weapons']
        self.assertNotIn('bioBonus',weapons['knife'])
        self.assertNotIn('bioBonus',weapons['longya'])
        self.assertEqual(sum(w.get('bioBonus')==0 for w in weapons.values()),15)
        self.assertEqual(v1['economy']['pools']['dragon']['price'], 45)
        self.assertEqual(len(v1['economy']['pools']['dragonkin']['weights']), 9)
        for bad in (-1,501,True,1.5,'20',None):
            weapons['rifle']['bioBonus']=bad
            await self.post('validate',{'config':v1},status=400,editor=True)
        weapons['rifle']['bioBonus']=25
        weapons['pistol']['bioBonus']=10
        weapons['longya']['heavyDamage']=835
        v1['rules']['bulletBonus']['perInfection']=15
        await self.post('publish', {'base':1,'config':v1}, editor=True)
        await self.editor.close()
        await self.client.close()
        await self.start()
        self.assertEqual(self.store.cfg.snapshot(),v1)
        self.assertEqual(self.store.profile(self.pid),self.a['profile'])
        rollback = await (await self.editor.get('/api/versions/1')).json()
        await self.post('publish',{'base':2,'config':rollback},editor=True)
        self.assertEqual(self.store.cfg.weapons['rifle']['bioBonus'],0)
        self.assertEqual(self.store.cfg.weapons['longya']['heavyDamage'],900)
        self.assertEqual(self.store.cfg.rules['bulletBonus']['perInfection'],30)
        self.assertEqual(self.store.cfg.rules['heroes'], migrated)

    async def test_bad_json_and_player_preview(self):
        for body in (b'[]', b'{"user":NaN}', b'{"test":1,"test":2}', b'{"x":' + b'8'*5000 + b'}',
                     b'{"x": "\xff"}', b'{"x":' + b'['*1500 + b'0' + b']'*1500 + b'}'):
            with self.subTest(start=body[:20]):
                resp = await self.client.post('/api/register', data=body, headers={'Content-Type':'application/json'})
                self.assertEqual(resp.status, 400)
        await self.post('register', {**self.creds,'username':'另一账户','nickname':[]}, status=400)
        await self.post('equip', {'revision':True, 'nickname':'旧存档'}, self.a, 409)
        await self.post('equip', {'loadout':[{}, 'pistol', 'knife']}, self.a, 400)
        await self.post('equip', {'skins':{'rifle':[]}}, self.a, 400)
        await self.post('buy', {'requestId':'invalid','item':'smg','version':True}, self.a, 409)
        await self.post('draw', {'requestId':'invalid','pool':'dragon','version':1,'count':False}, self.a, 400)
        await self.post('publish', {'base':True,'config':self.store.defaults}, status=400, editor=True)
        path = 'users/'+str(self.pid)
        change = dict(revision=1, coins=230, points=120, note='内部备注')
        await self.post(path, {**change,'preview':'true'}, status=400, editor=True)
        await self.post(path, {**change,'inventory':[{}]}, status=400, editor=True)
        await self.post(path, {**change,'note':[]}, status=400, editor=True)
        trial = await self.post(path, {**change, 'preview':True}, editor=True)
        self.assertEqual(trial['profile']['coins'], 230)
        self.assertEqual(self.store.profile(self.pid),self.a['profile'])
        result = await self.post(path, change, editor=True)
        self.assertEqual(result['history'][0]['details']['note'], change['note'])
        public = await self.post('equip', {'coins':20000,'points':10000}, self.a)
        self.assertEqual(public['profile'], result['profile'])
        self.assertFalse(set(public['history'][0]['details']) & {'before','after','note'})

    async def test_same_file_concurrent_publish(self):
        second = Store(Config(), self.file)
        self.addCleanup(second.close)
        self.store.publish(Config(), 1, "第一份")
        with self.assertRaises(Problem):
            second.publish(Config(), 1, "第二份")
        self.assertEqual([v['id'] for v in second.versions()], [2, 1])

    async def test_invalid_config_and_probability(self):
        defaults = self.store.defaults
        validate(defaults, defaults)
        for path, bad in [
            ('rules.heroes.tiers', {}), ('rules.heroes.classes', {}), ('rules.heroes.tiers.5.slots', 5),
            ('rules.heroes.classes.falcon.blinkEvery', 0), ('rules.heroes.classes.falcon.rangeMul', -1),
            ('rules.heroes.classes.falcon.ability.blinkEvery', 2.5),
            ('rules.heroes.classes.falcon.ability.distance', 0), ('rules.heroes.classes.falcon.ability.bonus', 501),
            ('economy.items.smg.price', -1), ('economy.items.smg.style', 'bot'),
            ('economy.pools.dragon.weights', {'yanlong':0}), ('economy.starter', ['knife']),
            ('weapons.weapons.rifle.rpm', 0), ('weapons.weapons.rifle.model', 'nope'),
            ('zombies.classes.hook.ability.duration', -5), ('zombies.classes.hook.name', '幽影'),
            ('rules.match.options', [2,5]), ('rules.match.rewards.1.ranks', []), ('rules.match.default', True),
            ('rules.coop.hpScale.easy',0), ('rules.hitbox.bodyRadius',-1),
            ('zombies.classes.hook.ability.minDistance',11), ('weapons.weapons.rifle.model','gun_smg'),
        ]:
            data = copy.deepcopy(defaults)
            target = data
            *keys, key = path.split('.')
            for k in keys:
                target = target[k]
            target[key] = bad
            with self.subTest(path=path), self.assertRaises(Problem):
                validate(data, defaults)
        cat=defaults['economy']
        self.assertEqual(len(cat['items']), 65)
        self.assertEqual(len([i for i in cat['items'].values() if i['kind']=='skin']), 34)
        pool={'weights':{'smg':1, 'sniper':2, 'rifle':7}}
        self.assertEqual(chances(cat, pool, {'rifle'}), {'smg':1, 'sniper':2})
