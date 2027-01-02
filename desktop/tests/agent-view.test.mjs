import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import { askUserOptions, budgetParts, canAutoSendQueuedMessage, canContinueAfterMaxIterations, contextCompactedCount, contextCompactedNotice, dequeueAgentMessage, enqueueAgentMessage, formatTokenCount, formatToolSeconds, isAskUserConfirmation, languageFromTlPath, latestAssistantMessage, latestPlanSteps, metricsParts, PLAN_STATUSES, planCurrentStep, planProgress, planSteps, removeQueuedAgentMessage, selectableAgentPlatforms, stageKey, toolArgSummary, toolStatusInfo } from '../renderer/src/lib/agentView.mjs';

test('工具卡片按状态与错误码区分取消、超时和失败', () => {
  assert.deepEqual(toolStatusInfo({ status: 'running' }), { key: 'agent_page_tool_status_running', tone: 'running' });
  assert.deepEqual(toolStatusInfo({ status: 'done' }), { key: 'agent_page_tool_status_done', tone: 'done' });
  assert.deepEqual(toolStatusInfo({ status: 'cancelled' }), { key: 'agent_page_tool_status_cancelled', tone: 'cancelled' });
  assert.deepEqual(toolStatusInfo({ status: 'failed', code: 'USER_CANCELLED' }), { key: 'agent_page_tool_status_cancelled', tone: 'cancelled' });
  assert.deepEqual(toolStatusInfo({ status: 'failed', code: 'CONFIRMATION_TIMEOUT' }), { key: 'agent_page_tool_status_timeout', tone: 'cancelled' });
  assert.deepEqual(toolStatusInfo({ status: 'failed', code: 'CONFIRMATION_STALE' }), { key: 'agent_page_tool_status_stale', tone: 'cancelled' });
  assert.deepEqual(toolStatusInfo({ status: 'failed', code: 'RPA_UNPACK_FAILED' }), { key: 'agent_page_tool_status_failed', tone: 'failed' });
});

test('工具卡片状态文案走 i18n，中英文都有', () => {
  const zh = fs.readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
  const en = fs.readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');
  const tools = [{ status: 'running' }, { status: 'done' }, { status: 'cancelled' }, { code: 'CONFIRMATION_TIMEOUT' }, { code: 'CONFIRMATION_STALE' }, { code: 'X' }];
  for (const tool of tools) {
    const { key } = toolStatusInfo(tool);
    assert.match(zh, new RegExp(`\\b${key}:`));
    assert.match(en, new RegExp(`\\b${key}:`));
  }
});

test('项目胶囊语言取 tl/<语言> 目录名', () => {
  assert.equal(languageFromTlPath('C:\\Games\\Demo\\game\\tl\\chinese'), 'chinese');
  assert.equal(languageFromTlPath('C:/Games/Demo/game/TL/schinese/sub'), 'schinese');
  assert.equal(languageFromTlPath('C:/Games/Demo/game/tl'), '');
  assert.equal(languageFromTlPath(''), '');
});

test('Agent 接口下拉排除不能调用工具的机翻格式', () => {
  const platforms = [
    { id: 1, api_format: 'OpenAI' },
    { id: 2, api_format: 'anthropic' },
    { id: 3, api_format: 'GoogleFree' },
    { id: 4, api_format: 'Bing' },
    { id: 5, api_format: 'SakuraLLM' },
    { id: 6 },
  ];
  assert.deepEqual(selectableAgentPlatforms(platforms).map((item) => item.id), [1, 2]);
  assert.deepEqual(selectableAgentPlatforms(null), []);
  assert.deepEqual(selectableAgentPlatforms(undefined), []);
});

test('阶段名映射到 i18n key，未知和空阶段不展示', () => {
  assert.equal(stageKey('detect'), 'agent_page_stage_detect');
  assert.equal(stageKey('translate'), 'agent_page_stage_translate');
  assert.equal(stageKey('done'), 'agent_page_stage_done');
  assert.equal(stageKey(''), '');
  assert.equal(stageKey(undefined), '');
  assert.equal(stageKey('mystery'), '');
});

test('token 数量按 K/M 压缩，0 和非法值为空', () => {
  assert.equal(formatTokenCount(200000), '200K');
  assert.equal(formatTokenCount(1000000), '1M');
  assert.equal(formatTokenCount(1500), '1.5K');
  assert.equal(formatTokenCount(0), '');
  assert.equal(formatTokenCount(undefined), '');
  assert.equal(formatTokenCount(Number.NaN), '');
  assert.equal(formatTokenCount(-1), '');
});

test('预算行给出上下文、可用输入、输出上限、消息上限与最大轮数', () => {
  assert.deepEqual(
    budgetParts({
      context_window: 200000,
      usable_tokens: 150000,
      max_output_tokens: 32000,
      max_messages: 600,
      max_iterations: 32,
    }),
    { context: '200K', usable: '150K', output: '32K', messages: '600', iterations: '32' },
  );
  assert.deepEqual(
    budgetParts({ context_window: 1500 }),
    { context: '1.5K', usable: '', output: '', messages: '', iterations: '' },
  );
  assert.deepEqual(
    budgetParts({}),
    { context: '', usable: '', output: '', messages: '', iterations: '' },
  );
  assert.deepEqual(
    budgetParts(undefined),
    { context: '', usable: '', output: '', messages: '', iterations: '' },
  );
  assert.deepEqual(
    budgetParts({ context_window: 0, max_iterations: 0 }),
    { context: '', usable: '', output: '', messages: '', iterations: '' },
  );
});

test('状态栏把轮次、步数、请求次数、吞吐、分项 token、缓存命中与上下文占比分开给出', () => {
  const parts = metricsParts({
    iterations: 25,
    steps: 2145,
    requests: 31,
    tokens_per_second: 221.4,
    input_tokens: 180_000,
    output_tokens: 47_000,
    total_tokens: 227_000_000,
    cache_hit_rate: 0.98,
    context_percent: 0.12,
  });

  assert.equal(parts.rounds, 25);
  assert.equal(parts.steps, 2145);
  assert.equal(parts.requests, 31);
  assert.equal(parts.tokensPerSecond, 221.4);
  assert.equal(parts.inputTokens, '180K');
  assert.equal(parts.outputTokens, '47K');
  assert.equal(parts.totalTokens, '227M');
  assert.equal(parts.cacheHitPercent, 98);
  assert.equal(parts.contextPercent, 12);
  assert.equal(parts.hasData, true);
});

test('没有步数时只报轮次，缓存命中缺失时返回 null 而不是 0', () => {
  const parts = metricsParts({ iterations: 3, cache_hit_rate: null, context_percent: 0 });

  assert.equal(parts.rounds, 3);
  assert.equal(parts.steps, 0);
  assert.equal(parts.cacheHitPercent, null);
  assert.equal(parts.contextPercent, 0);
  assert.equal(parts.hasData, true);
});

test('空 metrics 不触发状态栏，避免显示 0 轮 0 步', () => {
  for (const value of [undefined, null, {}, 'x']) {
    const parts = metricsParts(value);
    assert.equal(parts.hasData, false);
    assert.equal(parts.rounds, 0);
    assert.equal(parts.cacheHitPercent, null);
  }
});

test('缓存命中率被夹在 0 到 1 之间', () => {
  assert.equal(metricsParts({ iterations: 1, cache_hit_rate: 1.5 }).cacheHitPercent, 100);
  assert.equal(metricsParts({ iterations: 1, cache_hit_rate: -0.2 }).cacheHitPercent, 0);
});

test('planSteps 优先读取 data.steps，仅 running 时回退 arguments.steps 并按后端规则归一化', () => {
  const fromData = planSteps({
    name: 'update_agent_plan',
    status: 'done',
    arguments: { steps: [{ title: '旧参数', status: 'pending' }] },
    data: {
      steps: [
        { id: '1', title: ' 排查日志 ', status: 'COMPLETED', note: '  发现 2 处告警 ' },
        { content: '补建角色卡', status: 'IN_PROGRESS', note: '' },
        '跳过空步骤前的字符串步骤',
        { title: '   ', status: 'pending' },
        { title: '未知状态归待办', status: 'weird', note: '  说明  ' },
        { title: '跳过项', status: 'skipped' },
      ],
    },
  });
  assert.deepEqual(fromData, [
    { id: '1', title: '排查日志', status: 'completed', note: '发现 2 处告警' },
    { id: '2', title: '补建角色卡', status: 'in_progress', note: '' },
    { id: '3', title: '跳过空步骤前的字符串步骤', status: 'pending', note: '' },
    { id: '4', title: '未知状态归待办', status: 'pending', note: '说明' },
    { id: '5', title: '跳过项', status: 'skipped', note: '' },
  ]);
  assert.deepEqual(planProgress(fromData), { done: 2, total: 5 });

  // running 且无 data.steps 时退回 arguments.steps
  const runningFallback = planSteps({
    name: 'update_agent_plan',
    status: 'running',
    arguments: { steps: [{ title: '读取源码', status: 'in_progress' }] },
  });
  assert.deepEqual(runningFallback, [{ id: '1', title: '读取源码', status: 'in_progress', note: '' }]);

  // 非 running 且无 data.steps 时不退回 arguments.steps
  assert.equal(
    planSteps({
      name: 'update_agent_plan',
      status: 'failed',
      arguments: { steps: [{ title: '失败参数', status: 'pending' }] },
    }),
    null,
  );
  // 空步骤与非计划工具返回 null
  assert.equal(planSteps({ name: 'update_agent_plan', status: 'done', data: { steps: [{ title: '  ' }] } }), null);
  assert.equal(planSteps({ name: 'read_project_file', status: 'done', data: { steps: ['x'] } }), null);
  assert.equal(planSteps(null), null);
  assert.deepEqual(planProgress(null), { done: 0, total: 0 });
});

test('MAX_ITERATIONS 失败且会话空闲时才允许继续', () => {
  const failed = { role: 'assistant', status: 'failed', error_code: 'MAX_ITERATIONS' };
  assert.equal(canContinueAfterMaxIterations({ sessionStatus: 'idle', connected: true, message: failed }), true);
  assert.equal(canContinueAfterMaxIterations({ sessionStatus: 'running', connected: true, message: failed }), false);
  assert.equal(canContinueAfterMaxIterations({ sessionStatus: 'idle', connected: false, message: failed }), false);
  assert.equal(canContinueAfterMaxIterations({ sessionStatus: 'idle', connected: true, message: { ...failed, error_code: 'REQUEST_FAILED' } }), false);
  assert.equal(latestAssistantMessage([{ role: 'user' }, failed, { role: 'user' }])?.error_code, 'MAX_ITERATIONS');
});

test('工具耗时格式化，缺值不显示', () => {
  assert.equal(formatToolSeconds(1.23), '1.2s');
  assert.equal(formatToolSeconds(0), '0.0s');
  assert.equal(formatToolSeconds(undefined), '');
  assert.equal(formatToolSeconds(-1), '');
});

test('工具关键参数摘要优先 path/name/query，并截断长字符串', () => {
  assert.equal(toolArgSummary({ path: 'game/script.rpy', extra: true, note: 'x' }), 'path=game/script.rpy · extra=true');
  assert.equal(toolArgSummary({ query: '爱丽丝', name: 'card' }), 'name=card · query=爱丽丝');
  assert.equal(toolArgSummary({ path: 'a'.repeat(60) }).startsWith('path='), true);
  assert.ok(toolArgSummary({ path: 'a'.repeat(60) }).length < 60);
  assert.equal(toolArgSummary({ steps: [{ title: 'x' }] }), '');
  assert.equal(toolArgSummary(null), '');
});

test('当前计划步骤优先进行中，否则取第一个待办', () => {
  assert.equal(planCurrentStep([
    { title: '已完成', status: 'completed' },
    { title: '正在抽取', status: 'in_progress' },
    { title: '待翻译', status: 'pending' },
  ])?.title, '正在抽取');
  assert.equal(planCurrentStep([
    { title: '已完成', status: 'completed' },
    { title: '待翻译', status: 'pending' },
  ])?.title, '待翻译');
  assert.equal(planCurrentStep([{ title: '已完成', status: 'completed' }]), null);
  const steps = latestPlanSteps([
    { tools: [{ name: 'read_skill', status: 'done' }] },
    { tools: [{ name: 'update_agent_plan', status: 'done', data: { steps: [{ title: '回填', status: 'pending' }] } }] },
  ]);
  assert.equal(planCurrentStep(steps)?.title, '回填');
});

test('输入队列可追加、移除、出队，停止后暂停自动发送', () => {
  const queued = enqueueAgentMessage([], { id: '1', text: ' 下一条 ', attachments: [] });
  const withImage = enqueueAgentMessage(queued, { id: '2', text: '', attachments: [{ path: 'a.png' }] });
  assert.equal(withImage.length, 2);
  assert.equal(withImage[0].text, '下一条');
  assert.deepEqual(removeQueuedAgentMessage(withImage, '1').map((item) => item.id), ['2']);
  assert.equal(dequeueAgentMessage(withImage).next?.id, '1');
  assert.equal(canAutoSendQueuedMessage({ connected: true, sessionStatus: 'idle', queueLength: 1 }), true);
  assert.equal(canAutoSendQueuedMessage({ connected: true, sessionStatus: 'running', queueLength: 1 }), false);
  assert.equal(canAutoSendQueuedMessage({ connected: true, sessionStatus: 'idle', paused: true, queueLength: 1 }), false);
  assert.equal(canAutoSendQueuedMessage({ connected: true, sessionStatus: 'idle', confirmation: { id: 'c' }, queueLength: 1 }), false);
});

test('metrics 读取生成口径 tok/s 与最近一轮耗时', () => {
  const parts = metricsParts({
    iterations: 2,
    tokens_per_second: 88.2,
    generation_seconds: 4.5,
    rounds: [
      { iteration: 1, seconds: 1.2, input_tokens: 10, output_tokens: 4 },
      { iteration: 2, seconds: 3.3, input_tokens: 20, output_tokens: 8 },
    ],
    output_tokens: 12,
    total_tokens: 42,
  });
  assert.equal(parts.tokensPerSecond, 88.2);
  assert.equal(parts.lastRoundSeconds, 3.3);
  assert.equal(parts.generationSeconds, 4.5);
});

test('计划状态文案走 i18n，中英文完整对齐', () => {
  const zh = fs.readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
  const en = fs.readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');
  for (const status of PLAN_STATUSES) {
    const key = `agent_page_plan_status_${status}`;
    assert.match(zh, new RegExp(`\\b${key}:`));
    assert.match(en, new RegExp(`\\b${key}:`));
  }
});

test('ask_user 确认与推荐选项', () => {
  assert.equal(isAskUserConfirmation(null), false);
  assert.equal(isAskUserConfirmation({ name: 'unpack_rpa_files' }), false);
  assert.equal(isAskUserConfirmation({ name: 'ask_user' }), true);
  assert.equal(isAskUserConfirmation({ kind: 'ask_user', name: 'other' }), true);
  assert.deepEqual(askUserOptions({ options: [' 中文 ', '', '英文', '日文', '韩文', '法文', '德文'] }), ['中文', '英文', '日文', '韩文', '法文']);
  assert.deepEqual(askUserOptions({ arguments: { options: ['A', 'B'] } }), ['A', 'B']);
  assert.deepEqual(askUserOptions({}), []);
});

test('上下文压缩提示：无字段或 0 不显示，计数大于 0 填入文案', () => {
  const zh = '上下文过长，已自动压缩 {count} 次并重试';
  assert.equal(contextCompactedCount(null), 0);
  assert.equal(contextCompactedCount({}), 0);
  assert.equal(contextCompactedCount({ context_compacted_count: 0 }), 0);
  assert.equal(contextCompactedNotice({}, zh), '');
  assert.equal(contextCompactedCount({ context_compacted_count: 2 }), 2);
  assert.equal(contextCompactedNotice({ context_compacted_count: 2 }, zh), '上下文过长，已自动压缩 2 次并重试');
});

test('上下文压缩提示文案走 i18n，中英文都有', () => {
  const zh = fs.readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
  const en = fs.readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');
  assert.match(zh, /\bagent_page_context_compacted:/);
  assert.match(en, /\bagent_page_context_compacted:/);
});

test('ask_user 文案走 i18n，中英文都有', () => {
  const zh = fs.readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
  const en = fs.readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');
  for (const key of [
    'agent_page_tool_ask_user',
    'agent_page_ask_user_title',
    'agent_page_ask_user_submit',
    'agent_page_ask_user_placeholder',
    'agent_page_ask_user_skip',
    'agent_page_ask_user_aria',
  ]) {
    assert.match(zh, new RegExp(`\\b${key}:`));
    assert.match(en, new RegExp(`\\b${key}:`));
  }
});

test('完全权限设置开关与中英文案对齐', () => {
  const zh = fs.readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
  const en = fs.readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');
  const page = fs.readFileSync(new URL('../renderer/src/pages/AgentPage.tsx', import.meta.url), 'utf8');
  for (const key of [
    'agent_page_settings_full_access',
    'agent_page_settings_full_access_hint',
  ]) {
    assert.match(zh, new RegExp(`\\b${key}:`));
    assert.match(en, new RegExp(`\\b${key}:`));
  }
  assert.match(page, /values\.agent_full_access === true/);
  assert.match(page, /state\.setSetting\('agent_full_access', event\.target\.checked\)/);
  assert.match(page, /t\('agent_page_settings_full_access'\)/);
  assert.match(page, /t\('agent_page_settings_full_access_hint'\)/);
});

