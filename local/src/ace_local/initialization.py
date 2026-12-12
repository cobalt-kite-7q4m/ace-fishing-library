"""Client-shaped empty initial state for optional standalone systems.

These read-only initializations do not implement their growth transactions.
Unregistered actions still fail explicitly. Keep server choices here so that
future persisted implementations can replace one Service at a time.
"""


def empty_initial_states():
    """Return api, fields, purpose, and original response-consumer evidence."""
    return (
        ('FishingReqChatServerInfo', {
            # The original success reader calls Communicate unconditionally.
            # Keep its disabled transport on loopback port zero, never a DNS
            # name or official chat endpoint. This does not implement chat.
            'chat_server_info': {'server_ip': '127.0.0.1', 'server_dns': '127.0.0.1',
                'server_port': 0, 'login_key': 0, 'game_server_id': 0,
                'result': 0, 'message': ''},
            'hold_time': 86400, 'refresh_time': 86400, 'test': False,
            'chat_server_name': '', 'chat_server_url_list': {'show_user_guild_chat': ''},
        }, 'multiplayer chat deferred; disabled loopback transport, no chat service',
            'd__355.MoveNext 0x18f36e0; Communicate 0x442b708; ChatSocket.Connect 0x4276dc0'),
        ('FishingReqSeasonFishBookInfo', {
            # ParseBookInfo iterates JSONObject.obj, keyed by season and grade.
            # No active season is a standalone default until collection growth
            # and rewards are implemented; regular fish-book progress is separate.
            'season_fish_book_user_info': {},
            'period_info': {'left_time': 0, 'season_num': 0},
        }, 'no active seasonal fish-book event; seasonal collection and rewards pending',
            'SeasonBookInfo.ParseBookInfo 0x1aa56d4: object dictionary; period_info optional'),
        ('FishingReqGuildUpdate', {
            'ticker': {'new': 0, 'introduce': 0, 'board': 0},
            'guild_data': {'uid': 0, 'name': '', 'member_count': 0},
            'guildbattle_data': {}, 'guildbattle_len_point_data': {},
            'guildbattle_big_fish_trio_data': {},
            'invited_user_list': [], 'recommend_guild_list': [], 'guild_invite_list': [],
            'guild_tick': 0, 'guild_board': [],
        }, 'no guild membership or guild battles while multiplayer is deferred',
            'd__372.MoveNext 0x18f9ae0; JSONtoGuild 0x49d2864; JSONtoGuildTicker 0x49d26dc'),
        ('FishingReqGetPackageInfo', {
            # bonus_package lives within limited_inapp_package. An absent
            # bonus_package skips the cash-offer parser in d__312.
            'limited_inapp_package': {}, 'month_package_date': '',
            'inspection': False, 'dailystore_list': [], 'holiday_list': [],
        }, 'no real-money package offers; standalone inventory shop is separate',
            'd__312.MoveNext 0x1546d3c: limited package object; optional bonus_package'),
        ('FishingReqDailyQuestList', {
            'basic_info': {'left_time_init': 0, 'accepted_or_completed_quest_count': 0,
                'max_acceptable_quests_count': 0, 'rewarded_quest_count': 0},
            'refresh_info': {'total_refresh_count': 0, 'max_refresh_count': 0,
                'refresh_type': 0, 'need_currency_count': 0},
            'map_all_quests': [],
        }, 'empty daily quest initialization; generation and rewards pending',
            'QuestManager.ParseDailyQuestAll 0x406dae0'),
        ('FishingReqSymbolGetInfo', {
            'user_symbol_list': [], 'show_symbol_list': [],
            'event_discount_unlock_id_list': [],
            'event_discount_step_up_symbol_ids': [], 'event_discount_step_up_symbol_ids_2': [],
            'event_symbol_gacha_up_symbol_ids': [], 'event_symbol_gacha_up2_symbol_ids': [],
            'event_discount_step_up': False, 'event_discount_step_up_2': False,
            'event_discount_fish_card': False, 'event_discount_symbol_init': False,
            'event_symbol_gacha_up': False, 'event_symbol_gacha_up2': False,
        }, 'empty standalone symbol initialization; growth pending',
            'SymbolInfo.Parse 0x2090ac8; SetEventInfo 0x20919e0; SetEventInfo2 0x2092054'),
        ('FishingReqUserSkillGetInfo', {
            # The native preset has two active slots. Registration capacity is
            # a standalone choice; it is not inferred to be an official value.
            'active_max_regist_cnt': 2, 'used_powder': 0,
            'user_skill_info': {'all_learn_skill_list': [], 'all_active_skill_list': [],
                                'unlock_skill_list': []},
            'event_discount_unlock': False, 'event_discount_learn_cash': False,
            'event_discount_learn_coral': False,
        }, 'empty standalone skill initialization; learning pending',
            'ParseUserSkillInfo 0x4c60254; ParseEventInfo 0x4c60fac'),
        ('FishingReqUserInfoAD', {
            'ad_user_daily_info_list': [],
            'ad_user_weekly_mission': {
                'mission_id': 0, 'count_limit': 0, 'count_mission_complete': 0,
                'count_mission_complete_today': 0, 'count_limit_daily_mission_complete': 0,
                'left_time_next_reset': 0, 'left_time_next_start': 0,
            },
            'ad_user_weekly_mission_reward_list': [],
        }, 'standalone advertising disabled; no ad reward grants',
            'AdvertisingManager.ParseAdvertisingInfo 0x24a6fac'),
        ('FishingReqWeeklyMissionRewardDataAD', {'ad_weekly_mission_reward_data_list': []},
            'empty advertising mission reward definitions', 'ParseWeeklyMissionData 0x24a7c48'),
        ('FishingReqDeepSeaCrackInfo', {
            'is_exist_rank_reward': False, 'crack_cur_season_my_rank': 0,
            'crack_dungeon_lv_info': {'min': 0, 'max': 0},
            # This parser reads JSONObject.obj/Keys, not JSONObject.list.
            'crack_dungeon_reward_data': {},
        }, 'empty deep-sea dungeon initialization; dungeon content pending',
            'DeepSeaInfo.Parse 0x4671c40'),
        ('FishingReqDeepSeaCrackSeasonBuffList', {'season_buff_list': []},
            'standalone seasonal dungeon buffs absent', 'ParseSeasonEffect 0x4678128'),
        ('FishingReqRefineryUserInfoAll', {'refinery_info_list': []},
            'empty custom booster initialization; refinery growth pending',
            'ParseCustomBoosterInfo 0x4457dd8'),
        ('FishingReqWorldBossShopInfo', {'wb_shop_info': {
            'shop_index': 0, 'shop_left_time': 0, 'event_left_time': 0, 'is_event_time': False,
            'my_shop_log_list': [], 'total_shop_log_list': [],
        }}, 'world-boss shop inactive while multiplayer is deferred',
            'FantasyFishInfo.ParseWorldBossShopInfo 0x3d00c70'),
        ('FishingReqItemCollectInfo', {
            key: [] for key in ('item_collect_design_item_list', 'item_collect_event_list',
                'item_collect_invisible_list', 'item_collect_normal_list',
                'item_collect_progress_event_list', 'item_collect_progress_normal_list')
        }, 'empty item-collection initialization; collection rewards pending',
            'ItemCollectionManager.ParseCollectionInfo 0x4c8fb60'),
    )
