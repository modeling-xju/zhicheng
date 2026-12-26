/**
 * events.js — 跨视图刷新事件（零构建，CustomEvent）。
 * 生成、变更重算、反馈应用与助手动作完成后广播：
 *   zc:project-changed （项目数据已变：提示词、版本、变更、反馈、EVM…）
 *   zc:runs-changed    （运行记录已变：出现/更新了 run）
 * 每个视图在自身动作后也会 refresh/rerender；app.js 收到事件后刷新侧栏、顶栏与
 * 受影响的当前视图（source 与当前视图一致时跳过，避免重复渲染）。
 */

export const EVENTS = {
  project: 'zc:project-changed',
  runs: 'zc:runs-changed',
};

function dispatch(name, detail = {}) {
  try {
    window.dispatchEvent(new CustomEvent(name, { detail: { source: 'ui', ...detail } }));
  } catch {
    /* 非浏览器环境忽略 */
  }
}

export function emitProjectChanged(source = 'ui', detail = {}) {
  dispatch(EVENTS.project, { source, ...detail });
}

export function emitRunsChanged(source = 'ui', detail = {}) {
  dispatch(EVENTS.runs, { source, ...detail });
}

export function emitProjectAndRuns(source = 'ui', detail = {}) {
  emitProjectChanged(source, detail);
  emitRunsChanged(source, detail);
}
