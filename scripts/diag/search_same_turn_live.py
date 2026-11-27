"""真实LLM+真实搜索的隔离AgentLoop；无系统工具、记忆写入或语音输出。"""
import asyncio
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))


async def main():
    from yuiro.agent import AgentLoop, OpenAIProvider
    from yuiro.config import load_config
    from yuiro.keychain import load_llm_key, load_search_key
    from yuiro.tools.web_tool import DeepSeekSearchProvider, WebSearchTool

    parser = argparse.ArgumentParser()
    parser.add_argument('--extended', action='store_true')
    parser.add_argument('--entity', action='store_true')
    parser.add_argument('--intent', action='store_true')
    parser.add_argument('--output', default=None)
    args = parser.parse_args()

    cfg = load_config(ROOT / 'engine/config.toml')
    llm = OpenAIProvider(cfg.llm.base_url, cfg.llm.model, load_llm_key())

    class Provider(DeepSeekSearchProvider):
        async def search(self, query, top_k):
            queries.append(query)
            return await super().search(query, top_k)

    class Registry:
        def schemas(self, toolset=None):
            return [tool.schema()]

        async def execute(self, name, args, task_id, approval_callback=None):
            return await tool.run(args, task_id)

    tool = WebSearchTool(provider=Provider(api_key=load_search_key(), max_attempts=2))
    report = {'scope': 'isolated real AgentLoop+LLM+search; no user conversation/memory/PCM', 'runs': []}
    try:
        questions = (['昨天有什么大事', '2026年11月20日发生了什么大事',
                      '今天AI发生了什么大事', '今天有什么趣事'] if args.extended else
                     ['你知道millsage吗', '今天发生了什么大事', '今天有什么趣事'])
        if args.entity:
            questions = ['你知道millsage吗', '联网检索：millsage', 'millsage是什么', '不要联网，介绍一下millsage']
        if args.intent:
            questions = ['网上说millsage解散了，这是真的吗？', 'AIRI最近还在维护吗？', '帮我找一份Vue响应式的官方说明', '今天有点累，陪我聊聊']
        for index, question in enumerate(questions):
            queries = []
            agent = AgentLoop(llm=llm, tools_registry=Registry(), memory_retriever=None)
            parts, results = [], []
            started = time.perf_counter()
            async with asyncio.timeout(35):
                async for chunk in agent.send(f'probe-{index}', question):
                    if chunk.kind == 'reset':
                        parts.clear()
                    elif chunk.kind == 'token':
                        parts.append(chunk.content)
                    elif chunk.kind == 'tool_result':
                        results.append(json.loads(chunk.content))
            report['runs'].append({'question': question, 'input_count': 1,
                'elapsed_ms': round((time.perf_counter()-started)*1000, 2),
                'provider_queries': queries, 'tool_results': results, 'answer': ''.join(parts)})
    finally:
        await llm._client.close()
    filename = Path(args.output).name if args.output else f'search-same-turn-{time.time_ns()}.json'
    (ROOT / 'docs/plan' / filename).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps([{'question': r['question'], 'requests': len(r['provider_queries']),
        'elapsed_ms': r['elapsed_ms'], 'answered': bool(r['answer']),
        'statuses': [x.get('status') for x in r['tool_results']]} for r in report['runs']], ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(main())
