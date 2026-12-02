import {test,expect} from '@playwright/test';
import bundle from '../public/evaluation/bundle.json';
test('saved evaluation works with API requests blocked',async({page})=>{
 await page.route('**/*',route=>new URL(route.request().url()).origin==='http://127.0.0.1:3010'?route.continue():route.abort());
 await page.goto('/');
 await expect(page.getByText('Saved evaluation · EIA-930 · CISO')).toBeVisible();
 await expect(page.getByRole('heading',{name:'Baseline comparison'})).toBeVisible();
 await expect(page.getByText('No measured results yet')).toHaveCount(0);
 const select=page.getByLabel('Evaluation origin');
 const options=select.locator('option'); expect(await options.count()).toBe(new Set(bundle.predictions.map(r=>r.origin)).size);
 await expect(page.getByText('Gradient boosting performed best in this experiment.',{exact:false})).toBeVisible();
 await expect(page.getByText('Hourly observations:',{exact:false})).toContainText('2026');
 await expect(page.getByText('January–March 2025',{exact:false})).toHaveCount(0);
 const second=await options.nth(1).getAttribute('value'); await select.selectOption(second!); await expect(select).toHaveValue(second!);
 await page.getByText('Accessible forecast values for this origin').click();
 await expect(page.locator('details tbody tr')).toHaveCount(24);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
 await page.screenshot({path:`../outputs/gridpulse-${page.viewportSize()!.width}.png`,fullPage:true});
});
