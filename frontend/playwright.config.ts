import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests',use:{baseURL:'http://127.0.0.1:3010'},webServer:{command:'pnpm exec next start -p 3010',url:'http://127.0.0.1:3010',reuseExistingServer:!process.env.CI},projects:[390,768,1440].map(width=>({name:`width-${width}`,use:{viewport:{width,height:1000}}}))});
