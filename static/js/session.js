// Текущий вход: пользователь, организация, права.
let state = null;
export const me = () => state;
export const isAdmin = () => !!(state && state.is_admin);
export function setMe(v) { state = v; }
// Организация может вести только свои шаблоны; остальную базу — администратор.
export const TENANT_EDITABLE = ['construction_templates', 'op_templates'];
export const canCreateIn = (coll) => isAdmin() || TENANT_EDITABLE.includes(coll);
