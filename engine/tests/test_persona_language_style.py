"""语言风格槽进入真实上下文、保持空配置兼容和双角色隔离。"""
from pathlib import Path
import pytest
from yuiro.agent.persona_style import calibrate_persona
from yuiro.config import AppConfig, PersonaConfig, MemoryConfig, config_apply
from yuiro.characters import CharacterStore

def test_empty_calibration_preserves_exact_prompt():
    assert calibrate_persona('原有人设。', '  \n') == '原有人设。'

def test_style_is_expression_guidance_not_execution_or_facts():
    value=calibrate_persona('角色身份。', '称呼：你。语尾：轻柔。')
    assert value.startswith('角色身份。')
    assert value.count('【语言风格校准】')==1
    assert '语尾：轻柔。' in value
    assert '不是事实' in value and '真实工具执行' in value

@pytest.mark.asyncio
async def test_factory_wires_same_style_to_context_and_legacy_path(tmp_path):
    from yuiro.agent import build_agent_loop
    loop=build_agent_loop(base_url='http://127.0.0.1:1/v1',model='test',api_key='test',
        persona=PersonaConfig(persona_prompt='身份保持温柔。',language_style='称呼你，避免客服口吻。',language_examples={'one':{'scene':'关心','user':'好累','reply':'先休息吧。'}}),
        memory_config=MemoryConfig(db_path=str(tmp_path/'memory.db'),embedder='md5'))
    first=await loop._context_messages('style','你好','',[])
    loop._context=None
    second=await loop._context_messages('style','你好','',[])
    for messages in [first,second]:
        system='\n'.join(m['content'] for m in messages if m['role']=='system')
        assert system.count('【语言风格校准】')==1
        assert '称呼你，避免客服口吻。' in system
        assert '身份保持温柔。' in system
        assert '先休息吧。' in system and system.count('用户示例')==1

def test_character_style_roundtrip_and_clear_do_not_inherit_other_role(tmp_path):
    store=CharacterStore(tmp_path/'config.toml');shared=AppConfig()
    for role,style in [('hiyori','轻快吐槽。'),('hotaru','安静柔和。')]:
        cfg=AppConfig();config_apply(cfg,{'persona':{'language_style':style}});store.save(role,cfg)
    assert store.resolve('hiyori',shared).persona.language_style=='轻快吐槽。'
    cfg=store.resolve('hotaru',shared);assert cfg.persona.language_style=='安静柔和。'
    cfg.persona.language_style='';store.save('hotaru',cfg)
    assert store.resolve('hotaru',shared).persona.language_style==''
    assert store.resolve('hiyori',shared).persona.language_style=='轻快吐槽。'


def test_examples_only_and_incomplete_are_not_real_messages():
    assert calibrate_persona('身份', '', {'one':{'user':'问题','reply':''}})=='身份'
    prompt=calibrate_persona('身份','',{'one':{'scene':'关心','user':'好累','reply':'休息吧。'}})
    assert '休息吧。' in prompt and '不是真实历史' in prompt
    assert calibrate_persona('身份','',{})=='身份'

def test_nested_examples_persist_per_character(tmp_path):
    store=CharacterStore(tmp_path/'config.toml');cfg=AppConfig()
    cfg.persona.language_examples={'example_1':{'scene':'关心','user':'好累。','reply':'先休息吧。\n我陪你。'}}
    store.save('hotaru',cfg);store.save('hiyori',AppConfig())
    assert store.resolve('hotaru',AppConfig()).persona.language_examples==cfg.persona.language_examples
    assert store.resolve('hiyori',AppConfig()).persona.language_examples=={}
    cfg.persona.language_examples={};store.save('hotaru',cfg)
    assert store.resolve('hotaru',AppConfig()).persona.language_examples=={}


def test_twelve_examples_not_silently_limited_to_eight():
    examples={str(i):{'scene':str(i),'user':f'未见问题{i}','reply':f'示例回答{i}。'} for i in range(12)}
    prompt=calibrate_persona('身份','',examples)
    assert prompt.count('用户示例')==12 and '示例回答11' in prompt

@pytest.mark.asyncio
async def test_style_budget_does_not_displace_core_or_current_user():
    from yuiro.context import ContextEngine, ContextBudget
    engine=ContextEngine(system_prompt='安全规则',persona_prompt='核心身份',
                         speech_style='语言风格'*3000,budget=ContextBudget(total=300))
    messages=await engine.build(session_id='budget',user_text='本轮用户请求')
    text=''.join(m['content'] for m in messages)
    assert '安全规则' in text and '核心身份' in text and '本轮用户请求' in text
    assert '语言风格' not in text

def test_holdout_inputs_are_independent_from_reference():
    import re
    from yuiro.eval import load_scenarios
    path=Path(__file__).parents[1]/'yuiro/eval/scenarios/hotaru_style_holdout.jsonl'
    scenarios=load_scenarios(str(path))
    preset=Path(__file__).parents[2]/'shell/src/renderer/src/dev/personaStylePreset.ts'
    examples=re.findall(r"user:'([^']*)'",preset.read_text(encoding='utf-8'))
    assert len(scenarios)==12 and all(s.input not in examples for s in scenarios)
