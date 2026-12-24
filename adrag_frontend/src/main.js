import '@fortawesome/fontawesome-free/css/all.min.css'
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router/index.js'
import './styles/dialogLayout.css'

// Remove credentials and profile data left by earlier versions.
for (const key of ['admin_token', 'admin_id', 'admin_name', 'user_token', 'user_id', 'user_name', 'user_role', 'user_department_name', 'user_department_active']) {
  sessionStorage.removeItem(key)
}

createApp(App).use(createPinia()).use(router).mount('#app')
