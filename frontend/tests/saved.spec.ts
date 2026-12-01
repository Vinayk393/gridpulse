import {test,expect} from '@playwright/test';
test('saved evaluation works with API requests blocked',async({page})=>{
 await page.route('**/*',route=>new URL(route.request().url()).origin==='http://127.0.0.1:3010'?route.continue():route.abort());
 await page.goto('/');
 await expect(page.getByText('Saved evaluation · EIA-930 · CISO')).toBeVisible();
 await expect(page.getByRole('heading',{name:'Baseline comparison'})).toBeVisible();
 await expect(page.getByText('No measured results yet')).toHaveCount(0);
 const select=page.getByLabel('Evaluation origin');
 const options=select.locator('option'); expect(await options.count()).toBe(15);
 const second=await options.nth(1).getAttribute('value'); await select.selectOption(second!); await expect(select).toHaveValue(second!);
 await page.getByText('Accessible forecast values for this origin').click();
 await expect(page.locator('details tbody tr')).toHaveCount(24);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
 await page.screenshot({path:`../outputs/gridpulse-${page.viewportSize()!.width}.png`,fullPage:true});
});
