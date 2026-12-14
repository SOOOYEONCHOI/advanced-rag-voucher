import axios from 'axios';

export const http = axios.create({
  baseURL: '/api',
});

export const sessionHeaders = { 'X-ADRAG-Request': '1' };

export const authConfig = (config = {}) => ({
  ...config,
  headers: {
    ...(config.headers || {}),
    ...sessionHeaders,
  },
});

export const adminAuthConfig = authConfig;
