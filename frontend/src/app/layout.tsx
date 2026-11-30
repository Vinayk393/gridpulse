import './globals.css';
import type { Metadata } from 'next';
export const metadata: Metadata = { title: 'GridPulse — Electricity demand, in context', description: 'An explainable electricity demand forecasting prototype built with EIA-930 data.' };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body>{children}</body></html>; }
