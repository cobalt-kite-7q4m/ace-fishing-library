import importlib.util
import json
from pathlib import Path
import threading
import urllib.error
import urllib.request

from ace_local.backend import LocalBackend
from ace_local.packet_v5 import request_frame, decode_response_frame


def test_matching_revision_snapshot_survives_updates_to_live_cache(tmp_path):
    root=Path(__file__).resolve().parents[1]
    spec=importlib.util.spec_from_file_location('local_server_snapshot_test',root/'scripts/ac_local_backend_server.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    live=tmp_path/'patch_font'
    fixed=tmp_path/'revisions/patch_font/f6184'
    for folder in (live,fixed):
        folder.mkdir(parents=True)
        (folder/'ver.txt').write_text('f6184')
        (folder/'hash.txt').write_bytes(b'original-manifest')
        (folder/'font5.txt.zip').write_bytes(b'original-archive')
    selected=module.snapshot_cache_root(tmp_path,live,'patch_font')
    (live/'ver.txt').write_text('f6211')
    (live/'font5.txt.zip').write_bytes(b'newer-archive')
    assert selected==fixed
    assert module.cache_version(selected)=='f6184'
    assert (selected/'font5.txt.zip').read_bytes()==b'original-archive'
    (live/'ver.txt').write_text('f6184')
    (live/'hash.txt').write_bytes(b'different-manifest')
    assert module.snapshot_cache_root(tmp_path,live,'patch_font')==live


def test_game_launcher_keeps_one_profile_from_the_first_run(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_start_local_client_trial as launcher
    profile = tmp_path / 'local-game/local-profile.json'
    monkeypatch.setattr(launcher, 'LOCAL_PROFILE', profile)
    first = launcher.local_service_command(tmp_path / 'run-one', 30)
    assert first[first.index('--profile-path') + 1] == str(profile)
    assert '--reference-folder' not in first
    assert first[first.index('--seconds') + 1] == '150'
    profile.parent.mkdir()
    profile.write_text('{}')
    (profile.parent / 'reference.private').mkdir()
    later = launcher.local_service_command(tmp_path / 'run-two', 0)
    assert later[later.index('--profile-path') + 1] == str(profile)
    assert '--reference-folder' not in later
    assert later[later.index('--seconds') + 1] == '0'
    assert first[first.index('--folder') + 1] != later[later.index('--folder') + 1]


def test_authenticated_reload_preserves_live_session_and_request_log_identity(tmp_path):
    root=Path(__file__).resolve().parents[1]
    spec=importlib.util.spec_from_file_location('local_server_reload_test',root/'scripts/ac_local_backend_server.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    backend=LocalBackend(tmp_path/'profile.json',{},'123','456')
    assets=tmp_path/'assets'
    assets.mkdir()
    (assets/'Fi_9998_01.unity3d').write_bytes(b'original-local-asset-test')
    (assets/'dynamic_font.unity3d').write_bytes(b'font-bundle')
    (assets/'android.zip').write_bytes(b'android-asset-package')
    (assets/'ver.txt').write_bytes(b'asset_revision')
    data, fonts = tmp_path/'data', tmp_path/'fonts'
    data.mkdir()
    fonts.mkdir()
    (data/'ver.txt').write_bytes(b'data_revision')
    (data/'hash.txt').write_bytes(b'data-manifest')
    (data/'data3.txt').write_bytes(b'data-bytes')
    (data/'first.zip').write_bytes(b'imported-archive')
    (data/'_pack.zip').write_bytes(b'data-package')
    (data/'data3.txt.zip').write_bytes(b'data-table-archive')
    (fonts/'ver.txt').write_bytes(b'font_revision')
    (fonts/'hash.txt').write_bytes(b'font-manifest')
    (fonts/'font5.txt').write_bytes(b'font-bytes')
    (fonts/'bm_ch_hans.txt_0.alpha').write_bytes(b'font-atlas')
    (fonts/'bm_ch_hans.txt_0.alpha.zip').write_bytes(b'font-atlas-archive')
    backend.bootstrap_config.update(asset_root=str(assets), patch_data_root=str(data), patch_font_root=str(fonts))
    backend.set_resources({'gold':777})
    backend.dispatch({'api': 'FishingReqUserMySetSave', 'no': 0, 'name': 'local'})
    backend.dispatch({'api': 'FishingReqUserMySetSelectMap', 'my_set_rid': 1, 'my_set_no': 0,
                      'map_id_list': [{'M_0001': 1}]})
    from ace_local import presets, initialization
    original_preset_wire = presets.wire
    original_initial_states = initialization.empty_initial_states
    session=backend.sessions.begin()
    session.secret='123'
    session.master_secret='456'
    server=module.Server(backend,'LOCAL_TEST_CONTROL',folder=tmp_path)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base=f'http://127.0.0.1:{server.server_port}'
    try:
        request=urllib.request.Request(base+'/local/reload',data=b'')
        try:
            opener.open(request,timeout=15)
            raise AssertionError('Reload must require its local control token')
        except urllib.error.HTTPError as error:
            assert error.code==403
        request=urllib.request.Request(base+'/local/reload',data=b'',headers={'X-Local-Control':'LOCAL_TEST_CONTROL'})
        with opener.open(request,timeout=30) as response:
            assert json.load(response)['sessions_preserved'] is True
        assert server.backend is not backend
        assert server.backend.sessions.get(session.device_id) is session
        assert server.backend.profile.gold==777
        assert presets.wire is not original_preset_wire
        assert initialization.empty_initial_states is not original_initial_states
        synced = server.backend.dispatch({'api': 'FishingReqSyncLive'})['res']
        assert synced['user_my_set']['list'][0]['name'] == 'local'
        assert synced['my_set_map']['M_0001'] == 1
        frame=request_frame(json.dumps({'api':'FishingReqLogin'}).encode(),'456',123,
                            simple=False,first=False,duid=session.device_id,user_uid='1',user_did='2')
        request=urllib.request.Request(base+server.gateway_path,data=frame)
        with opener.open(request,timeout=15) as response:
            value=json.loads(decode_response_frame(response.read(),'456').payload)
        assert value['res']['gold']==777
        entries=[json.loads(row) for row in (tmp_path/'events.jsonl').read_text(encoding='utf8').splitlines()]
        assert entries[-1]['api']=='FishingReqLogin'
        assert 'api' not in entries[0]  # control requests cannot inherit a game API's name
        with opener.open(base+'/assets/version/Fi_9998_01.unity3d',timeout=15) as response:
            assert response.read()==b'original-local-asset-test'
        frame = request_frame(json.dumps({'api': 'first_data'}).encode(), '456', 124,
                              simple=False, first=False, duid=session.device_id, user_uid='1', user_did='2')
        request = urllib.request.Request(base+server.gateway_path, data=frame)
        with opener.open(request, timeout=15) as response:
            first_data = json.loads(decode_response_frame(response.read(), '456').payload)['data']
        assert first_data['patch_url'] == first_data['nu_patch_url'] == base+'/assets/'
        assert (first_data['patch_version'], first_data['nu_data_v'], first_data['nu_font_v']) == (
            'asset_revision', 'data_revision', 'font_revision')
        assert first_data['dynamic_font_name'] == 'SourceHanSansM'
        for sequence, api, expected in (
            (125, 'download_log', {'code': 100, 'data': {}}),
            (126, 'FishingReqCompBaseInfo', {'result': {'code': 100, 'message': ''}, 'res': {}}),
            (127, 'FishingReqFriendV4GetList', {'result': {'code': 100, 'message': ''},
                'res': {'need_sync': True, 'friend_list': []}}),
            (128, 'FishingReqAppGuardValidation', {'result': {'code': 100, 'message': ''}, 'res': {}}),
        ):
            frame = request_frame(json.dumps({'api': api}).encode(), '456', sequence,
                simple=False, first=False, duid=session.device_id, user_uid='1', user_did='2')
            with opener.open(urllib.request.Request(base+server.gateway_path, data=frame), timeout=15) as response:
                assert json.loads(decode_response_frame(response.read(), '456').payload) == expected
        profile_before_optional_queries = backend.path.read_bytes()
        initialized = {}
        for sequence, api in enumerate((
            'FishingReqGuildUpdate', 'FishingReqGetPackageInfo', 'FishingReqDailyQuestList',
            'FishingReqSymbolGetInfo', 'FishingReqUserSkillGetInfo', 'FishingReqUserInfoAD',
            'FishingReqWeeklyMissionRewardDataAD', 'FishingReqDeepSeaCrackInfo',
            'FishingReqDeepSeaCrackSeasonBuffList', 'FishingReqRefineryUserInfoAll',
            'FishingReqWorldBossShopInfo', 'FishingReqItemCollectInfo',
            'FishingReqSeasonFishBookInfo',
            'FishingReqChatServerInfo',
        ), 129):
            frame = request_frame(json.dumps({'api': api}).encode(), '456', sequence,
                simple=False, first=False, duid=session.device_id, user_uid='1', user_did='2')
            with opener.open(urllib.request.Request(base+server.gateway_path, data=frame), timeout=15) as response:
                decoded = json.loads(decode_response_frame(response.read(), '456').payload)
            assert decoded['result']['code'] == 100
            initialized[api] = decoded['res']
        # Native consumers have materially different null/list/object and
        # root/nested contracts. These checks follow those readers, not a
        # shared response dictionary used by the implementation.
        skill = initialized['FishingReqUserSkillGetInfo']
        assert type(skill['active_max_regist_cnt']) is int and skill['active_max_regist_cnt'] > 0
        assert 'active_max_regist_cnt' not in skill['user_skill_info']
        for name in ('all_learn_skill_list', 'all_active_skill_list', 'unlock_skill_list'):
            assert isinstance(skill['user_skill_info'][name], list)
        assert isinstance(initialized['FishingReqDeepSeaCrackInfo']['crack_dungeon_reward_data'], dict)
        assert set(initialized['FishingReqDeepSeaCrackInfo']['crack_dungeon_lv_info']) == {'min', 'max'}
        for api, fields in (
            ('FishingReqSymbolGetInfo', ('user_symbol_list', 'show_symbol_list')),
            ('FishingReqUserInfoAD', ('ad_user_daily_info_list', 'ad_user_weekly_mission_reward_list')),
            ('FishingReqWeeklyMissionRewardDataAD', ('ad_weekly_mission_reward_data_list',)),
            ('FishingReqDeepSeaCrackSeasonBuffList', ('season_buff_list',)),
            ('FishingReqRefineryUserInfoAll', ('refinery_info_list',)),
        ):
            for name in fields:
                assert isinstance(initialized[api][name], list)
        assert isinstance(initialized['FishingReqWorldBossShopInfo']['wb_shop_info'], dict)
        assert all(isinstance(v, list) for v in initialized['FishingReqItemCollectInfo'].values())
        seasonal = initialized['FishingReqSeasonFishBookInfo']
        assert isinstance(seasonal['season_fish_book_user_info'], dict)
        assert seasonal['period_info']['season_num'] == 0
        assert type(seasonal['period_info']['left_time']) is int
        chat = initialized['FishingReqChatServerInfo']
        assert chat['chat_server_info']['server_dns'] == '127.0.0.1'
        assert chat['chat_server_info']['server_port'] == 0
        assert chat['refresh_time'] > 0
        assert chat['chat_server_url_list']['show_user_guild_chat'] == ''
        assert initialized['FishingReqGuildUpdate']['guild_data']['uid'] == 0
        assert type(initialized['FishingReqGuildUpdate']['guild_tick']) is int
        for name in ('guild_board', 'guild_invite_list', 'invited_user_list', 'recommend_guild_list'):
            assert isinstance(initialized['FishingReqGuildUpdate'][name], list)
        for name in ('guildbattle_data', 'guildbattle_len_point_data', 'guildbattle_big_fish_trio_data'):
            assert isinstance(initialized['FishingReqGuildUpdate'][name], dict)
        packages = initialized['FishingReqGetPackageInfo']
        assert isinstance(packages['limited_inapp_package'], dict)
        assert 'bonus_package' not in packages['limited_inapp_package']
        assert packages['inspection'] is False
        assert isinstance(packages['month_package_date'], str)
        assert isinstance(packages['dailystore_list'], list) and isinstance(packages['holiday_list'], list)
        daily = initialized['FishingReqDailyQuestList']
        assert isinstance(daily['map_all_quests'], list)
        assert set(daily['basic_info']) == {'left_time_init', 'accepted_or_completed_quest_count',
            'max_acceptable_quests_count', 'rewarded_quest_count'}
        assert set(daily['refresh_info']) == {'total_refresh_count', 'max_refresh_count',
            'refresh_type', 'need_currency_count'}
        assert backend.path.read_bytes() == profile_before_optional_queries
        for relative, content in {
            'asset_revision/ver.txt': b'asset_revision',
            'asset_revision/android.zip': b'android-asset-package',
            'asset_revision/android/Fi_9998_01.unity3d': b'original-local-asset-test',
            'data_revision/hash.txt': b'data-manifest',
            'patch_data/data3.txt': b'data-bytes',
            'data_revision/first.zip': b'imported-archive',
            'data_revision/_pack.zip': b'data-package',
            'data_revision/data3.txt.zip': b'data-table-archive',
            'font_revision/hash.txt': b'font-manifest',
            'patch_font/font5.txt': b'font-bytes',
            'font_revision/bm_ch_hans.txt_0.alpha': b'font-atlas',
            'font_revision/bm_ch_hans.txt_0.alpha.zip': b'font-atlas-archive',
        }.items():
            with opener.open(first_data['nu_patch_url']+relative, timeout=15) as response:
                assert response.read() == content
        atlas = first_data['nu_patch_url']+'font_revision/bm_ch_hans.txt_0.alpha'
        for span, content, expected_range in (
            ('bytes=4-', b'-atlas', 'bytes 4-9/10'),
            ('bytes=1-3', b'ont', 'bytes 1-3/10'),
            ('bytes=-3', b'las', 'bytes 7-9/10'),
        ):
            with opener.open(urllib.request.Request(atlas, headers={'Range': span}), timeout=15) as response:
                assert response.status == 206
                assert response.headers['Content-Range'] == expected_range and response.read() == content
        try:
            opener.open(urllib.request.Request(atlas, headers={'Range': 'bytes=10-'}), timeout=15)
            raise AssertionError('A range beyond the asset should be rejected')
        except urllib.error.HTTPError as error:
            assert error.code == 416 and error.headers['Content-Range'] == 'bytes */10'
        for bad in ('/assets/%2e%2e/Fi_9998_01.unity3d', '/assets/profile.json',
                    '/assets/font_revision/data3.txt', '/assets/font_revision/patch_data/hash.txt',
                    '/assets/font_old/hash.txt', '/assets/font_old/font5.txt',
                    '/assets/patch_font/font_old/font5.txt',
                    '/assets/patch_data/data_old/_pack.zip', '/assets/font_revision/_pack.zip'):
            try:
                opener.open(base+bad,timeout=15)
                raise AssertionError('Only imported bundle filenames may be served')
            except urllib.error.HTTPError as error:
                assert error.code==404
        try:
            opener.open(base+'/assets/missing.unity3d?token=do-not-log', timeout=15)
            raise AssertionError('Missing original assets must remain explicit')
        except urllib.error.HTTPError as error:
            assert error.code == 404
        entries = [json.loads(row) for row in (tmp_path/'events.jsonl').read_text().splitlines()]
        assert entries[-1]['asset_path'] == '/assets/missing.unity3d'
        assert entries[-1]['asset_found'] is False
        assert 'do-not-log' not in json.dumps(entries)
        assert any(row.get('asset_found') is True and row['asset_path'].endswith('android.zip')
                   for row in entries)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
