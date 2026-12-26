/**
 * members.js — V3 项目成员管理弹层。
 * owner/admin 可邀请（邮箱或手机号）、改角色（editor / viewer）、移除；editor 可查看名单；viewer 只读。
 */
import { api } from './api.js';
import { icon } from './icons.js';
import { esc, openModal, toast, errorToast, confirmDialog, spinner, runBusy } from './ui.js';
import { emitProjectChanged } from './events.js';
import { avatar, roleLabel, roleBadge, fullTime, timeAgo, selfUser } from './v3ui.js';

const ROLE_HINT = {
  owner: '所有者：可编辑档案、生成/重算、管理成员、发布到社区、删除项目。',
  admin: '管理员：可管理任意项目与成员。',
  editor: '编辑者：可编辑档案、生成与重算提示词、变更、反馈、发布与执行；不能管理成员或删除项目。',
  viewer: '只读成员：可浏览项目全部内容与导出，但不能修改档案、生成、发布或执行。',
};

function safeArr(v, fallback = []) {
  if (Array.isArray(v)) return v;
  if (v && Array.isArray(v.items)) return v.items;
  return fallback;
}

function normalizeMembers(res) {
  const r = res || {};
  const owner = r.owner || null;
  const raw = safeArr(r.members);
  const members = raw.map((m) => (m && m.user ? m : { user: m, role: m?.role || 'viewer', created_at: m?.created_at })).filter((m) => m.user);
  return {
    owner,
    members,
    my_role: r.my_role || null,
    can_manage: !!r.can_manage,
  };
}

function memberRowHtml(m, canManage, me) {
  const u = m.user || {};
  const isMe = me && String(me.id) === String(u.id);
  return `<li class="member-row" data-member-row="${esc(u.id || '')}">
    ${avatar(u, { size: 38 })}
    <div class="member-row__main">
      <span class="member-row__name">${esc(u.name || '未命名用户')}${isMe ? ' <em class="member-you">你</em>' : ''} ${roleBadge(m.role || 'viewer')}</span>
      <span class="member-row__meta">${esc(u.email || u.phone || '—')}${m.created_at ? ` · 加入于 ${esc(timeAgo(m.created_at))}` : ''}</span>
    </div>
    <div class="member-row__side">
      ${canManage
        ? `<label class="member-role-pick"><span class="sr-only">修改 ${esc(u.name || '成员')} 的角色</span>
            <select class="select select--sm" data-member-role data-user-id="${esc(u.id || '')}" data-user-name="${esc(u.name || '')}">
              <option value="editor" ${m.role === 'editor' ? 'selected' : ''}>编辑者 editor</option>
              <option value="viewer" ${m.role === 'viewer' ? 'selected' : ''}>只读 viewer</option>
            </select>
          </label>
          <button type="button" class="btn btn--danger-ghost btn--sm" data-member-remove data-user-id="${esc(u.id || '')}" data-user-name="${esc(u.name || '')}">${icon('trash', 13)}<span>移除</span></button>`
        : `<span class="member-readonly">${icon('lock', 12)} ${esc(roleLabel(m.role || 'viewer'))}</span>`}
    </div>
  </li>`;
}

function renderMembers(data, projectName) {
  const { owner, members, my_role: myRole, can_manage: canManage } = data;
  const me = selfUser();
  return `<div class="members-inner" data-members-inner>
    <section class="members-hero">
      <div class="members-hero__main">
        <span class="kicker kicker--cinnabar">${icon('users', 11)} COLLABORATORS · 项目成员</span>
        <h3 class="members-hero__title">谁可以一起打磨这个项目</h3>
        <p class="members-hero__desc">${esc(projectName || '当前项目')} · 你是 <b>${esc(roleLabel(myRole || 'viewer'))}</b>${canManage ? '，可以邀请成员并调整角色。' : '，仅所有者或管理员可以调整成员。'}</p>
        <div class="members-hero__chips">
          <span class="pill pill--soft">${icon('user', 12)} 所有者 1 人</span>
          <span class="pill pill--soft">${icon('users', 12)} 协作成员 ${members.length} 人</span>
          <span class="pill pill--soft">${icon(canManage ? 'shield' : 'lock', 12)} ${canManage ? '你可管理成员' : '只读查看成员'}</span>
        </div>
      </div>
    </section>

    <section class="members-section">
      <div class="members-section__head">
        <span class="kicker kicker--muted">OWNER</span>
        <h4 class="members-section__title">项目所有者</h4>
      </div>
      ${owner ? `<ul class="member-list">
        <li class="member-row member-row--owner">
          ${avatar(owner, { size: 38 })}
          <div class="member-row__main">
            <span class="member-row__name">${esc(owner.name || '未命名用户')} ${roleBadge('owner')}</span>
            <span class="member-row__meta">${esc(owner.email || owner.phone || '—')} · 创建并拥有该项目，可管理成员与删除项目</span>
          </div>
          <div class="member-row__side"><span class="member-readonly">${icon('shield', 12)} 所有者</span></div>
        </li>
      </ul>` : `<p class="members-note">未读取到所有者信息。</p>`}
    </section>

    <section class="members-section">
      <div class="members-section__head">
        <span class="kicker kicker--muted">COLLABORATORS</span>
        <h4 class="members-section__title">协作成员 <small>${members.length} 人</small></h4>
      </div>
      ${members.length
        ? `<ul class="member-list">${members.map((m) => memberRowHtml(m, canManage, me)).join('')}</ul>`
        : `<div class="members-empty">${icon('users', 22)}<div><b>还没有协作成员</b><span>${canManage ? '在下方邀请已注册用户，一起编辑档案或只读围观。' : '项目所有者还没有邀请其他成员。'}</span></div></div>`}
    </section>

    ${canManage ? `<section class="members-invite" aria-label="邀请成员">
      <div class="members-section__head">
        <span class="kicker kicker--muted">INVITE</span>
        <h4 class="members-section__title">邀请已注册用户</h4>
      </div>
      <form class="members-invite__form" data-member-invite novalidate>
        <label class="members-field members-field--account">
          <span class="members-field__label">邮箱或手机号</span>
          <input class="input" type="text" name="account" placeholder="name@example.com 或 13800000000" autocomplete="off" required>
        </label>
        <label class="members-field members-field--role">
          <span class="members-field__label">角色</span>
          <select class="select" name="role">
            <option value="editor" selected>编辑者 editor</option>
            <option value="viewer">只读 viewer</option>
          </select>
        </label>
        <button type="submit" class="btn btn--primary members-invite__btn" data-member-invite-btn>${icon('plus', 15)}<span>邀请成员</span></button>
      </form>
      <p class="members-note" data-member-error hidden role="alert"></p>
      <p class="members-note">${icon('info', 13)} 只能邀请已经注册的账号；对方会在自己的「我的项目」里看到该项目。${ROLE_HINT.editor} ${ROLE_HINT.viewer}</p>
    </section>` : `<p class="members-note">${icon('lock', 13)} 当前角色为「${esc(roleLabel(myRole || 'viewer'))}」，成员名单只读；如需调整成员，请联系项目所有者或管理员。</p>`}

    <section class="members-roles">
      <div class="members-role"><b>${roleBadge('owner')} 所有者</b><span>全部权限：编辑、生成、成员、发布、删除。</span></div>
      <div class="members-role"><b>${roleBadge('editor')} 编辑者</b><span>可编辑档案、生成与重算、变更、反馈、发布与执行；不能管理成员。</span></div>
      <div class="members-role"><b>${roleBadge('viewer')} 只读</b><span>可浏览与导出，所有写操作被禁用；项目页会显示只读提示。</span></div>
    </section>
  </div>`;
}

export async function openMembersModal({ ctx, projectId = null, onChanged = null } = {}) {
  const pid = projectId || (ctx?.projectId) || '';
  if (!pid) {
    toast('请先选择一个项目', { type: 'error' });
    return null;
  }
  let latest = null;

  return openModal({
    title: '项目成员',
    kicker: 'MEMBERS · 协作',
    subtitle: '邀请已注册用户一起打磨项目，并决定对方是「编辑者」还是「只读成员」。',
    size: 'md',
    className: 'modal--members',
    body: `<div class="members-modal">
      <div class="members-loading">${spinner(22)}<span>正在读取成员名单…</span></div>
    </div>`,
    actions: [{ label: '完成', value: true, variant: 'ghost' }],
    onMount: ({ body, close }) => {
      let alive = true;
      const wrap = body.querySelector('.members-modal');
      const projectName = ctx?.store?.detail?.project?.data?.name || '';
      const projectLabel = projectName || ctx?.projectName || '当前项目';

      const showError = (message) => {
        const el = wrap?.querySelector('[data-member-error]');
        if (el) {
          el.hidden = !message;
          el.innerHTML = message ? `${icon('alert-circle', 14)}<span>${esc(message)}</span>` : '';
        } else if (message) {
          toast(message, { type: 'error' });
        }
      };

      const load = async () => {
        try {
          const res = await api.getMembers(pid);
          if (!alive) return;
          latest = normalizeMembers(res);
          wrap.innerHTML = renderMembers(latest, projectLabel);
          showError('');
        } catch (err) {
          if (!alive) return;
          if (err?.status === 403 || err?.status === 404) {
            wrap.innerHTML = `<div class="members-error">${icon('lock', 26)}<h4>无法查看成员</h4><p>${esc(err?.message || '你没有查看该项目成员名单的权限。')}</p></div>`;
          } else {
            wrap.innerHTML = `<div class="members-error">${icon('alert-circle', 26)}<h4>成员名单加载失败</h4><p>${esc(err?.message || '请稍后重试')}</p><button type="button" class="btn btn--ghost btn--sm" data-members-retry>${icon('refresh', 14)}<span>重试</span></button></div>`;
          }
        }
      };

      const notifyChanged = async () => {
        try { emitProjectChanged({ source: 'members' }); } catch { /* ignore */ }
        if (typeof onChanged === 'function') {
          try { await onChanged(latest); } catch { /* ignore */ }
        }
        if (ctx && typeof ctx.refresh === 'function') {
          try { await ctx.refresh({ rerender: false }); } catch { /* ignore */ }
        }
      };

      wrap.addEventListener('click', async (ev) => {
        const target = ev.target instanceof Element ? ev.target : null;
        if (!target) return;
        const retry = target.closest('[data-members-retry]');
        if (retry) {
          wrap.innerHTML = `<div class="members-loading">${spinner(22)}<span>正在读取成员名单…</span></div>`;
          await load();
          return;
        }
        const removeBtn = target.closest('[data-member-remove]');
        if (removeBtn) {
          const uid = removeBtn.dataset.userId || '';
          const uname = removeBtn.dataset.userName || '该成员';
          if (!uid) return;
          const ok = await confirmDialog({
            title: '移除该成员？',
            message: `移除「${uname}」后，对方将立即失去对项目的访问权限；其历史编辑与提示词版本保留。`,
            confirmLabel: '确认移除',
            danger: true,
            kicker: 'MEMBERS · 移除成员',
          });
          if (!ok) return;
          try {
            await runBusy(removeBtn, () => api.removeMember(pid, uid), { busyText: '移除中…' });
            toast(`已移除成员「${uname}」`, { type: 'success' });
            await notifyChanged();
            await load();
          } catch (err) {
            errorToast(err, '移除成员失败');
          }
        }
      });

      wrap.addEventListener('change', async (ev) => {
        const target = ev.target instanceof Element ? ev.target : null;
        const sel = target?.closest('[data-member-role]');
        if (!sel) return;
        const uid = sel.dataset.userId || '';
        const uname = sel.dataset.userName || '该成员';
        const role = sel.value;
        if (!uid || !['editor', 'viewer'].includes(role)) return;
        const prev = latest?.members?.find((m) => String(m.user?.id) === String(uid))?.role;
        if (prev === role) return;
        const ok = await confirmDialog({
          title: role === 'viewer' ? '改为只读成员？' : '改为编辑者？',
          message: role === 'viewer'
            ? `「${uname}」将只能浏览与导出，无法修改档案、生成提示词、发布或执行。`
            : `「${uname}」将可以编辑档案、生成与重算提示词、变更、反馈、发布与执行（仍不能管理成员或删除项目）。`,
          confirmLabel: role === 'viewer' ? '改为只读' : '改为编辑者',
          danger: role === 'viewer',
          kicker: 'MEMBERS · 角色调整',
        });
        if (!ok) {
          if (prev) sel.value = prev;
          return;
        }
        try {
          sel.disabled = true;
          await api.updateMember(pid, uid, { role });
          toast(`已将「${uname}」的角色改为${role === 'viewer' ? '只读成员' : '编辑者'}`, { type: 'success' });
          await notifyChanged();
          await load();
        } catch (err) {
          errorToast(err, '修改角色失败');
          if (prev) sel.value = prev;
          sel.disabled = false;
        }
      });

      wrap.addEventListener('submit', async (ev) => {
        const form = ev.target instanceof Element ? ev.target.closest('[data-member-invite]') : null;
        if (!form) return;
        ev.preventDefault();
        const input = form.querySelector('[name="account"]');
        const roleSel = form.querySelector('[name="role"]');
        const btn = form.querySelector('[data-member-invite-btn]');
        const account = (input?.value || '').trim();
        const role = roleSel?.value === 'viewer' ? 'viewer' : 'editor';
        if (!account) {
          showError('请输入已注册用户的邮箱或手机号。');
          input?.focus();
          return;
        }
        let payload;
        if (account.includes('@')) {
          if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(account)) {
            showError('邮箱格式看起来不正确，请检查后重试。');
            input?.focus();
            return;
          }
          payload = { email: account, role };
        } else {
          const digits = account.replace(/[\s-]/g, '');
          if (!/^\+?\d{6,15}$/.test(digits)) {
            showError('请输入正确的邮箱地址，或 6–15 位手机号。');
            input?.focus();
            return;
          }
          payload = { phone: digits, role };
        }
        showError('');
        try {
          await runBusy(btn, () => api.addMember(pid, payload), { busyText: '邀请中…' });
          toast(`已邀请 ${account} 成为${role === 'viewer' ? '只读成员' : '编辑者'}`, { type: 'success', title: '成员已加入' });
          await notifyChanged();
          await load();
        } catch (err) {
          const status = err?.status;
          const code = err?.code || err?.details?.code || '';
          let msg = err?.message || '邀请失败，请稍后重试';
          if (status === 404 || code === 'USER_NOT_FOUND') msg = '没有找到该用户：请确认对方已注册（邮箱或手机号需与注册时一致）。';
          else if (status === 409 || code === 'ALREADY_MEMBER') msg = '该用户已经是项目成员，无需重复邀请。';
          else if (status === 422) msg = err?.message || '不能邀请该账号（例如对方是项目所有者）。';
          else if (status === 403) msg = '只有项目所有者或管理员可以邀请成员。';
          showError(msg);
          if (status === 404 || status === 409) input?.focus();
        }
      });

      load();
    },
  });
}
