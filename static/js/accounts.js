// Учётные записи: смена пароля; для администратора — организации (клиенты) и их пользователи.
import { api } from './api.js';
import { h, clear, modal, confirmDlg, field, toast, emptyState, menuButton } from './ui.js';
import { me } from './session.js';

const inp = (type, ph, ac) => h('input', { type, placeholder: ph || '', autocomplete: ac || 'off', autocapitalize: 'off' });

function genPassword() {
  const abc = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  const a = new Uint32Array(10);
  crypto.getRandomValues(a);
  return Array.from(a, (x) => abc[x % abc.length]).join('');
}

function passField(label, el, hint) {
  return field(label, h('div.row', el, h('button.btn.sm', { type: 'button', onclick: () => { el.type = 'text'; el.value = genPassword(); } }, 'Придумать')), hint);
}

export function passwordDialog() {
  const old = inp('password', '', 'current-password');
  const nw = inp('password', 'не короче 6 символов', 'new-password');
  const nw2 = inp('password', '', 'new-password');
  modal('Смена пароля', h('div.col', field('Текущий пароль', old), field('Новый пароль', nw), field('Повторите новый пароль', nw2),
    h('p.muted.small', 'После смены пароля вход на других устройствах будет сброшен.')), {
    actions: [{ label: 'Отмена' }, {
      label: 'Сменить', primary: true, onClick: async () => {
        if (nw.value !== nw2.value) { toast('Новые пароли не совпадают', 'error'); return false; }
        await api.post('/api/auth/password', { old: old.value, new: nw.value });
        toast('Пароль изменён', 'ok');
        return true;
      },
    }],
  });
}

function credsNote(login, password) {
  return h('div.msg', 'Передайте клиенту: адрес ', h('b', location.origin), ', логин ', h('b', login), ', пароль ', h('b', password),
    '. Пароль больше нигде не показывается.');
}

export async function accountsPage(root) {
  const page = h('div.page');
  root.appendChild(page);
  if (!me().is_admin) { clear(page, h('div.msg.err', 'Раздел доступен только администратору.')); return; }
  const note = h('div');

  const render = (list) => {
    const cards = list.map((t) => {
      const users = h('table.list', h('thead', h('tr', h('th', 'Логин'), h('th', 'Имя'), h('th', 'Права'), h('th', 'Последний вход'), h('th', 'Статус'), h('th'))),
        h('tbody', t.users.map((u) => h('tr',
          h('td', h('b', u.login)), h('td', u.name || ''), h('td', u.role === 'admin' ? 'администратор' : 'пользователь'),
          h('td.muted', (u.last_login || '').replace('T', ' ').slice(0, 16) || '—'),
          h('td', u.active ? h('span.badge.ok', 'активен') : h('span.badge', 'отключён')),
          h('td.actions', u.id === me().user.id ? h('span.muted.small', 'это вы') : menuButton('⋯', [
            { label: 'Задать новый пароль', onClick: () => resetPassword(u) },
            { label: u.active ? 'Отключить вход' : 'Включить вход', onClick: async () => render(await api.put('/api/admin/users/' + u.id, { active: !u.active })) },
            { label: 'Переименовать', onClick: () => renameUser(u) },
            '-',
            { label: 'Удалить пользователя', onClick: async () => { if (await confirmDlg(`Удалить пользователя «${u.login}»? Данные организации останутся.`)) render(await api.del('/api/admin/users/' + u.id)); } },
          ], '.sm'))))));
      return h('div.card.card-pad.col', { style: { marginBottom: '14px' } },
        h('div.row',
          h('h2', { style: { margin: 0 } }, t.name),
          t.is_own ? h('span.badge.ok', 'ваша организация') : null,
          t.active ? null : h('span.badge', 'отключена'),
          h('span.muted.small', `заказов: ${t.orders_count} · пользователей: ${t.users.length}`),
          h('div.right.row',
            h('button.btn.sm', { onclick: () => addUser(t) }, '+ Пользователь'),
            t.is_own ? null : menuButton('⋯', [
              { label: 'Переименовать', onClick: () => renameTenant(t) },
              { label: t.active ? 'Отключить доступ' : 'Включить доступ', onClick: async () => render(await api.put('/api/admin/tenants/' + t.id, { active: !t.active })) },
              '-',
              { label: 'Удалить организацию со всеми данными…', onClick: () => deleteTenant(t) },
            ], '.sm'))),
        t.users.length ? users : emptyState('Нет пользователей'));
    });
    clear(page,
      h('div.page-head', h('h1', 'Организации и пользователи'), h('button.btn.primary.right', { onclick: () => addTenant() }, '+ Организация (клиент)')),
      h('p.muted', 'У каждой организации свои заказы, сделки, контакты, задачи и настройки компании. База фурнитуры, профилей, комплектов и DXF — общая: её видят все, а изменяете только вы. Свои шаблоны конструкций и обработки организации могут создавать сами.'),
      note, ...cards);
  };

  const addTenant = () => {
    const name = inp('text', 'ООО «Стекольщик»');
    const login = inp('text', 'латиница, цифры, . _ -');
    const pass = inp('text', '', 'new-password');
    pass.value = genPassword();
    const person = inp('text', 'Иван Петров');
    modal('Новая организация', h('div.col', field('Название организации', name), field('Логин для входа', login), passField('Пароль', pass), field('Имя пользователя', person, 'необязательно')), {
      actions: [{ label: 'Отмена' }, {
        label: 'Создать', primary: true, onClick: async () => {
          const r = await api.post('/api/admin/tenants', { name: name.value, login: login.value.trim(), password: pass.value, user_name: person.value });
          render(r);
          clear(note, credsNote(login.value.trim(), pass.value));
          return true;
        },
      }],
    });
  };
  const addUser = (t) => {
    const login = inp('text', 'латиница, цифры, . _ -');
    const pass = inp('text', '', 'new-password');
    pass.value = genPassword();
    const person = inp('text', '');
    const role = h('select', h('option', { value: 'user' }, 'пользователь'), t.is_own ? h('option', { value: 'admin' }, 'администратор (полный доступ)') : null);
    modal(`Пользователь в «${t.name}»`, h('div.col', field('Логин', login), passField('Пароль', pass), field('Имя', person), field('Права', role)), {
      actions: [{ label: 'Отмена' }, {
        label: 'Добавить', primary: true, onClick: async () => {
          render(await api.post(`/api/admin/tenants/${t.id}/users`, { login: login.value.trim(), password: pass.value, name: person.value, role: role.value }));
          clear(note, credsNote(login.value.trim(), pass.value));
          return true;
        },
      }],
    });
  };
  const resetPassword = (u) => {
    const pass = inp('text', '', 'new-password');
    pass.value = genPassword();
    modal(`Новый пароль для «${u.login}»`, h('div.col', passField('Пароль', pass), h('p.muted.small', 'Текущие входы этого пользователя будут сброшены.')), {
      actions: [{ label: 'Отмена' }, {
        label: 'Сохранить', primary: true, onClick: async () => {
          render(await api.put('/api/admin/users/' + u.id, { password: pass.value }));
          clear(note, credsNote(u.login, pass.value));
          return true;
        },
      }],
    });
  };
  const renameUser = (u) => {
    const n = inp('text'); n.value = u.name || '';
    modal('Имя пользователя', field('Имя', n), { actions: [{ label: 'Отмена' }, { label: 'Сохранить', primary: true, onClick: async () => { render(await api.put('/api/admin/users/' + u.id, { name: n.value })); return true; } }] });
  };
  const renameTenant = (t) => {
    const n = inp('text'); n.value = t.name;
    modal('Название организации', field('Название', n), { actions: [{ label: 'Отмена' }, { label: 'Сохранить', primary: true, onClick: async () => { render(await api.put('/api/admin/tenants/' + t.id, { name: n.value })); return true; } }] });
  };
  const deleteTenant = (t) => {
    const n = inp('text', t.name);
    modal('Удаление организации', h('div.col',
      h('div.msg.err', `Будут безвозвратно удалены все заказы (${t.orders_count}), изделия, сделки, контакты, задачи, свои шаблоны и пользователи организации «${t.name}». Резервная копия базы перед этим не создаётся автоматически — при необходимости сделайте её в Настройках.`),
      field('Для подтверждения введите название организации', n)), {
      actions: [{ label: 'Отмена' }, {
        label: 'Удалить навсегда', danger: true, onClick: async () => {
          render(await api.del(`/api/admin/tenants/${t.id}?confirm=${encodeURIComponent(n.value)}`));
          toast('Организация удалена', 'ok');
          return true;
        },
      }],
    });
  };

  render(await api.get('/api/admin/tenants'));
}
