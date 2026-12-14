import { defineStore } from 'pinia';
import { authApi } from '../api/authApi';

const emptyUser = () => ({ user_id: '', user_name: '', token_type: '' });

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: emptyUser(),
    sessionReady: false,
    sessionVersion: 0,
  }),

  getters: {
    isAdmin: (state) => state.user.role === 'admin',
    hasUser: (state) => Boolean(state.user.user_id) && state.user.role !== 'admin',
    displayName: (state) => state.user.user_name || state.user.user_id,
    role: (state) => state.user.role || 'user',
    isManager: (state) => state.user.role === 'manager',
    departmentName: (state) => state.user.department_name || '',
    departmentInactive: (state) => Boolean(state.user.user_id) && state.user.role !== 'admin' && state.user.department_active === false,
    departmentReadOnly: (state) => state.user.role === 'manager' && state.user.department_active === false,
  },

  actions: {
    setUser(profile) {
      this.user = profile?.user_id ? { ...profile } : emptyUser();
      this.sessionReady = true;
    },

    async syncUser() {
      const version = this.sessionVersion;
      try {
        const { data } = await authApi.getMe({ timeout: 5000 });
        if (version !== this.sessionVersion) return false;
        this.setUser(data);
        return Boolean(data?.user_id);
      } catch (error) {
        if (version === this.sessionVersion && [401, 403].includes(error.response?.status)) this.setUser(null);
        return false;
      }
    },

    async login(userId, password) {
      const { data } = await authApi.loginUser({ user_id: userId, password });
      this.sessionVersion++;
      this.setUser(data);
      return { role: this.role };
    },

    async logoutAny() {
      await authApi.logoutUser();
      this.sessionVersion++;
      this.setUser(null);
    },
  },
});
