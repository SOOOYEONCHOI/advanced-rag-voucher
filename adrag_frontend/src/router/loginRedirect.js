export const ADMIN_HOME_PATH = '/admin/users';

export function resolveLoginRedirect(router, role, redirect) {
  const home = role === 'admin' ? ADMIN_HOME_PATH : '/chat';
  if (typeof redirect !== 'string' || !redirect.startsWith('/') || redirect.startsWith('//')) return home;

  const target = router.resolve(redirect);
  const allowed = role === 'admin'
    ? target.meta.requiresAdminAuth || target.meta.requiresAdminOrManagerAuth
    : target.meta.requiresUserAuth || (role === 'manager' && (target.meta.requiresManagerAuth || target.meta.requiresAdminOrManagerAuth));

  return allowed ? target.fullPath : home;
}
