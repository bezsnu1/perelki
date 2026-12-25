#!/usr/bin/env node
/**
 * Perelki Wave 6 — Brand-Specific Sneaker Sizing Matrix (`scripts/brand_size_matrix.js`).
 *
 * Precyzyjna matryca konwersji rozmiarów US (Men / Women / GS Youth) ↔ UK ↔ EU ↔ CM/JP
 * dla 6 kluczowych marek resellu:
 *   - Nike & Jordan (US M/W +1.5 shift, UK = US M - 1 / US W - 2.5, GS 3.5Y–7Y -> EU 35.5–40)
 *   - adidas (francuska skala EU 1/3 i 2/3, US W +1.0 shift, UK = US M - 0.5 / US W - 1.5, US 10.5 = EU 44 2/3)
 *   - New Balance (UK = US M - 0.5, pomija EU 41 / 43.5 / 46, US W +1.5 shift, UK 9 = EU 43 vs Nike EU 44!)
 *   - Asics (pomija EU 43 i EU 45.5, US 9.5 = EU 43.5 vs Nike EU 43, US W +1.5 shift)
 *   - Salomon (skala EU 1/3 i 2/3, UK = US M - 0.5, US W +1.0 shift, US 9.5 = EU 43 1/3, US 10.5 = EU 44 2/3)
 *
 * Cel biznesowy:
 *   1. Eliminacja błędnego mapowania rozmiarów między markami (np. adidas EU 44 2/3 vs Nike EU 44.5, NB UK 9 vs Nike UK 9).
 *   2. Automatyczna ochrona przed pomyłką WMNS vs MENS (+1.5 US u Nike/NB/Asics, +1.0 US u adidas/Salomon).
 *   3. Twarde wyłapywanie rozmiarówek GS / Youth (3.5Y–7Y, max EU 40), żeby GS nigdy nie udawał dorosłego HOT EU 38–40.
 *
 * Zero zewnętrznych zależności npm (CommonJS + UMD `globalThis.PerelkiBrandSizeMatrix` + CLI).
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiBrandSizeMatrix = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  // ==========================================================================
  // 1. OFICJALNE TABELE ROZMIARÓW PER MARKA (US / UK / EU / CM / JP)
  // ==========================================================================

  const NIKE_MEN = [
    { us: 3.5, uk: 3.0, eu: '35.5', euNum: 35.5, cm: 22.5, jp: 225 },
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 23.0, jp: 230 },
    { us: 4.5, uk: 4.0, eu: '36.5', euNum: 36.5, cm: 23.5, jp: 235 },
    { us: 5.0, uk: 4.5, eu: '37.5', euNum: 37.5, cm: 23.5, jp: 235 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 24.0, jp: 240 },
    { us: 6.0, uk: 5.5, eu: '38.5', euNum: 38.5, cm: 24.0, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39', euNum: 39.0, cm: 24.5, jp: 245 },
    { us: 7.0, uk: 6.0, eu: '40', euNum: 40.0, cm: 25.0, jp: 250 },
    { us: 7.5, uk: 6.5, eu: '40.5', euNum: 40.5, cm: 25.5, jp: 255 },
    { us: 8.0, uk: 7.0, eu: '41', euNum: 41.0, cm: 26.0, jp: 260 },
    { us: 8.5, uk: 7.5, eu: '42', euNum: 42.0, cm: 26.5, jp: 265 },
    { us: 9.0, uk: 8.0, eu: '42.5', euNum: 42.5, cm: 27.0, jp: 270 },
    { us: 9.5, uk: 8.5, eu: '43', euNum: 43.0, cm: 27.5, jp: 275 },
    { us: 10.0, uk: 9.0, eu: '44', euNum: 44.0, cm: 28.0, jp: 280 },
    { us: 10.5, uk: 9.5, eu: '44.5', euNum: 44.5, cm: 28.5, jp: 285 },
    { us: 11.0, uk: 10.0, eu: '45', euNum: 45.0, cm: 29.0, jp: 290 },
    { us: 11.5, uk: 10.5, eu: '45.5', euNum: 45.5, cm: 29.5, jp: 295 },
    { us: 12.0, uk: 11.0, eu: '46', euNum: 46.0, cm: 30.0, jp: 300 },
    { us: 12.5, uk: 11.5, eu: '47', euNum: 47.0, cm: 30.5, jp: 305 },
    { us: 13.0, uk: 12.0, eu: '47.5', euNum: 47.5, cm: 31.0, jp: 310 },
    { us: 13.5, uk: 12.5, eu: '48', euNum: 48.0, cm: 31.5, jp: 315 },
    { us: 14.0, uk: 13.0, eu: '48.5', euNum: 48.5, cm: 32.0, jp: 320 },
    { us: 15.0, uk: 14.0, eu: '49.5', euNum: 49.5, cm: 33.0, jp: 330 },
  ];

  // Nike / Jordan Women's: US W = US M + 1.5, UK = US W - 2.5
  const NIKE_WOMEN = [
    { us: 5.0, uk: 2.5, eu: '35.5', euNum: 35.5, cm: 22.0, jp: 220 },
    { us: 5.5, uk: 3.0, eu: '36', euNum: 36.0, cm: 22.5, jp: 225 },
    { us: 6.0, uk: 3.5, eu: '36.5', euNum: 36.5, cm: 23.0, jp: 230 },
    { us: 6.5, uk: 4.0, eu: '37.5', euNum: 37.5, cm: 23.5, jp: 235 },
    { us: 7.0, uk: 4.5, eu: '38', euNum: 38.0, cm: 24.0, jp: 240 },
    { us: 7.5, uk: 5.0, eu: '38.5', euNum: 38.5, cm: 24.5, jp: 245 },
    { us: 8.0, uk: 5.5, eu: '39', euNum: 39.0, cm: 25.0, jp: 250 },
    { us: 8.5, uk: 6.0, eu: '40', euNum: 40.0, cm: 25.5, jp: 255 },
    { us: 9.0, uk: 6.5, eu: '40.5', euNum: 40.5, cm: 26.0, jp: 260 },
    { us: 9.5, uk: 7.0, eu: '41', euNum: 41.0, cm: 26.5, jp: 265 },
    { us: 10.0, uk: 7.5, eu: '42', euNum: 42.0, cm: 27.0, jp: 270 },
    { us: 10.5, uk: 8.0, eu: '42.5', euNum: 42.5, cm: 27.5, jp: 275 },
    { us: 11.0, uk: 8.5, eu: '43', euNum: 43.0, cm: 28.0, jp: 280 },
    { us: 11.5, uk: 9.0, eu: '44', euNum: 44.0, cm: 28.5, jp: 285 },
    { us: 12.0, uk: 9.5, eu: '44.5', euNum: 44.5, cm: 29.0, jp: 290 },
  ];

  // Nike / Jordan Grade School (Big Kids): 3.5Y – 7Y (max EU 40!)
  const NIKE_GS = [
    { us: 3.5, uk: 3.0, eu: '35.5', euNum: 35.5, cm: 22.5, jp: 225 },
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 23.0, jp: 230 },
    { us: 4.5, uk: 4.0, eu: '36.5', euNum: 36.5, cm: 23.5, jp: 235 },
    { us: 5.0, uk: 4.5, eu: '37.5', euNum: 37.5, cm: 23.5, jp: 235 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 24.0, jp: 240 },
    { us: 6.0, uk: 5.5, eu: '38.5', euNum: 38.5, cm: 24.0, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39', euNum: 39.0, cm: 24.5, jp: 245 },
    { us: 7.0, uk: 6.0, eu: '40', euNum: 40.0, cm: 25.0, jp: 250 },
  ];

  // adidas Men's: skala 1/3 i 2/3, UK = US M - 0.5, JP zgodne z metką języka (US 10.5 = UK 10 = EU 44 2/3 = JP 285)
  const ADIDAS_MEN = [
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.1, jp: 220 },
    { us: 4.5, uk: 4.0, eu: '36 2/3', euNum: 36.67, cm: 22.5, jp: 225 },
    { us: 5.0, uk: 4.5, eu: '37 1/3', euNum: 37.33, cm: 22.9, jp: 230 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.3, jp: 235 },
    { us: 6.0, uk: 5.5, eu: '38 2/3', euNum: 38.67, cm: 23.8, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39 1/3', euNum: 39.33, cm: 24.2, jp: 245 },
    { us: 7.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 24.6, jp: 250 },
    { us: 7.5, uk: 7.0, eu: '40 2/3', euNum: 40.67, cm: 25.0, jp: 255 },
    { us: 8.0, uk: 7.5, eu: '41 1/3', euNum: 41.33, cm: 25.5, jp: 260 },
    { us: 8.5, uk: 8.0, eu: '42', euNum: 42.0, cm: 25.9, jp: 265 },
    { us: 9.0, uk: 8.5, eu: '42 2/3', euNum: 42.67, cm: 26.3, jp: 270 },
    { us: 9.5, uk: 9.0, eu: '43 1/3', euNum: 43.33, cm: 26.7, jp: 275 },
    { us: 10.0, uk: 9.5, eu: '44', euNum: 44.0, cm: 27.1, jp: 280 },
    { us: 10.5, uk: 10.0, eu: '44 2/3', euNum: 44.67, cm: 27.6, jp: 285 },
    { us: 11.0, uk: 10.5, eu: '45 1/3', euNum: 45.33, cm: 28.0, jp: 290 },
    { us: 11.5, uk: 11.0, eu: '46', euNum: 46.0, cm: 28.4, jp: 295 },
    { us: 12.0, uk: 11.5, eu: '46 2/3', euNum: 46.67, cm: 28.8, jp: 300 },
    { us: 12.5, uk: 12.0, eu: '47 1/3', euNum: 47.33, cm: 29.3, jp: 305 },
    { us: 13.0, uk: 12.5, eu: '48', euNum: 48.0, cm: 29.7, jp: 310 },
    { us: 13.5, uk: 13.0, eu: '48 2/3', euNum: 48.67, cm: 30.1, jp: 315 },
    { us: 14.0, uk: 13.5, eu: '49 1/3', euNum: 49.33, cm: 30.5, jp: 320 },
  ];

  // adidas Women's: US W = US M + 1.0 (NIE +1.5!), UK = US W - 1.5
  const ADIDAS_WOMEN = [
    { us: 5.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.1, jp: 220 },
    { us: 5.5, uk: 4.0, eu: '36 2/3', euNum: 36.67, cm: 22.5, jp: 225 },
    { us: 6.0, uk: 4.5, eu: '37 1/3', euNum: 37.33, cm: 22.9, jp: 230 },
    { us: 6.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.3, jp: 235 },
    { us: 7.0, uk: 5.5, eu: '38 2/3', euNum: 38.67, cm: 23.8, jp: 240 },
    { us: 7.5, uk: 6.0, eu: '39 1/3', euNum: 39.33, cm: 24.2, jp: 245 },
    { us: 8.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 24.6, jp: 250 },
    { us: 8.5, uk: 7.0, eu: '40 2/3', euNum: 40.67, cm: 25.0, jp: 255 },
    { us: 9.0, uk: 7.5, eu: '41 1/3', euNum: 41.33, cm: 25.5, jp: 260 },
    { us: 9.5, uk: 8.0, eu: '42', euNum: 42.0, cm: 25.9, jp: 265 },
    { us: 10.0, uk: 8.5, eu: '42 2/3', euNum: 42.67, cm: 26.3, jp: 270 },
    { us: 10.5, uk: 9.0, eu: '43 1/3', euNum: 43.33, cm: 26.7, jp: 275 },
    { us: 11.0, uk: 9.5, eu: '44', euNum: 44.0, cm: 27.1, jp: 280 },
  ];

  // adidas Junior / GS: 3.5Y – 7Y (max EU 40)
  const ADIDAS_GS = [
    { us: 3.5, uk: 3.0, eu: '35.5', euNum: 35.5, cm: 21.6, jp: 215 },
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.1, jp: 220 },
    { us: 4.5, uk: 4.0, eu: '36 2/3', euNum: 36.67, cm: 22.5, jp: 225 },
    { us: 5.0, uk: 4.5, eu: '37 1/3', euNum: 37.33, cm: 22.9, jp: 230 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.3, jp: 235 },
    { us: 6.0, uk: 5.5, eu: '38 2/3', euNum: 38.67, cm: 23.8, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39 1/3', euNum: 39.33, cm: 24.2, jp: 245 },
    { us: 7.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 24.6, jp: 250 },
  ];

  // New Balance Men's / Unisex: UK = US M - 0.5; pomija EU 41, EU 43.5 i EU 46!
  const NB_MEN = [
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.0, jp: 220 },
    { us: 4.5, uk: 4.0, eu: '37', euNum: 37.0, cm: 22.5, jp: 225 },
    { us: 5.0, uk: 4.5, eu: '37.5', euNum: 37.5, cm: 23.0, jp: 230 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.5, jp: 235 },
    { us: 6.0, uk: 5.5, eu: '38.5', euNum: 38.5, cm: 24.0, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39.5', euNum: 39.5, cm: 24.5, jp: 245 },
    { us: 7.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 25.0, jp: 250 },
    { us: 7.5, uk: 7.0, eu: '40.5', euNum: 40.5, cm: 25.5, jp: 255 },
    { us: 8.0, uk: 7.5, eu: '41.5', euNum: 41.5, cm: 26.0, jp: 260 },
    { us: 8.5, uk: 8.0, eu: '42', euNum: 42.0, cm: 26.5, jp: 265 },
    { us: 9.0, uk: 8.5, eu: '42.5', euNum: 42.5, cm: 27.0, jp: 270 },
    { us: 9.5, uk: 9.0, eu: '43', euNum: 43.0, cm: 27.5, jp: 275 },
    { us: 10.0, uk: 9.5, eu: '44', euNum: 44.0, cm: 28.0, jp: 280 },
    { us: 10.5, uk: 10.0, eu: '44.5', euNum: 44.5, cm: 28.5, jp: 285 },
    { us: 11.0, uk: 10.5, eu: '45', euNum: 45.0, cm: 29.0, jp: 290 },
    { us: 11.5, uk: 11.0, eu: '45.5', euNum: 45.5, cm: 29.5, jp: 295 },
    { us: 12.0, uk: 11.5, eu: '46.5', euNum: 46.5, cm: 30.0, jp: 300 },
    { us: 12.5, uk: 12.0, eu: '47', euNum: 47.0, cm: 30.5, jp: 305 },
    { us: 13.0, uk: 12.5, eu: '47.5', euNum: 47.5, cm: 31.0, jp: 310 },
    { us: 14.0, uk: 13.5, eu: '49', euNum: 49.0, cm: 32.0, jp: 320 },
  ];

  // New Balance Women's: US W = US M + 1.5, UK = US W - 2.0
  const NB_WOMEN = [
    { us: 5.0, uk: 3.0, eu: '35', euNum: 35.0, cm: 22.0, jp: 220 },
    { us: 5.5, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.5, jp: 225 },
    { us: 6.0, uk: 4.0, eu: '36.5', euNum: 36.5, cm: 23.0, jp: 230 },
    { us: 6.5, uk: 4.5, eu: '37', euNum: 37.0, cm: 23.5, jp: 235 },
    { us: 7.0, uk: 5.0, eu: '37.5', euNum: 37.5, cm: 24.0, jp: 240 },
    { us: 7.5, uk: 5.5, eu: '38', euNum: 38.0, cm: 24.5, jp: 245 },
    { us: 8.0, uk: 6.0, eu: '39', euNum: 39.0, cm: 25.0, jp: 250 },
    { us: 8.5, uk: 6.5, eu: '40', euNum: 40.0, cm: 25.5, jp: 255 },
    { us: 9.0, uk: 7.0, eu: '40.5', euNum: 40.5, cm: 26.0, jp: 260 },
    { us: 9.5, uk: 7.5, eu: '41', euNum: 41.0, cm: 26.5, jp: 265 },
    { us: 10.0, uk: 8.0, eu: '41.5', euNum: 41.5, cm: 27.0, jp: 270 },
    { us: 10.5, uk: 8.5, eu: '42.5', euNum: 42.5, cm: 27.5, jp: 275 },
    { us: 11.0, uk: 9.0, eu: '43', euNum: 43.0, cm: 28.0, jp: 280 },
  ];

  // New Balance Big Kids (GS): 3.5Y – 7Y
  const NB_GS = [
    { us: 3.5, uk: 3.0, eu: '35.5', euNum: 35.5, cm: 21.5, jp: 215 },
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.0, jp: 220 },
    { us: 4.5, uk: 4.0, eu: '37', euNum: 37.0, cm: 22.5, jp: 225 },
    { us: 5.0, uk: 4.5, eu: '37.5', euNum: 37.5, cm: 23.0, jp: 230 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.5, jp: 235 },
    { us: 6.0, uk: 5.5, eu: '38.5', euNum: 38.5, cm: 24.0, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39', euNum: 39.0, cm: 24.5, jp: 245 },
    { us: 7.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 25.0, jp: 250 },
  ];

  // Asics Men's / Unisex: UK = US M - 1.0; POMIJA EU 41, EU 43 oraz EU 45.5! (US 9.5 = EU 43.5)
  const ASICS_MEN = [
    { us: 4.0, uk: 3.0, eu: '36', euNum: 36.0, cm: 22.5, jp: 225 },
    { us: 4.5, uk: 3.5, eu: '37', euNum: 37.0, cm: 23.0, jp: 230 },
    { us: 5.0, uk: 4.0, eu: '37.5', euNum: 37.5, cm: 23.5, jp: 235 },
    { us: 5.5, uk: 4.5, eu: '38', euNum: 38.0, cm: 24.0, jp: 240 },
    { us: 6.0, uk: 5.0, eu: '39', euNum: 39.0, cm: 24.5, jp: 245 },
    { us: 6.5, uk: 5.5, eu: '39.5', euNum: 39.5, cm: 25.0, jp: 250 },
    { us: 7.0, uk: 6.0, eu: '40', euNum: 40.0, cm: 25.25, jp: 253 },
    { us: 7.5, uk: 6.5, eu: '40.5', euNum: 40.5, cm: 25.5, jp: 255 },
    { us: 8.0, uk: 7.0, eu: '41.5', euNum: 41.5, cm: 26.0, jp: 260 },
    { us: 8.5, uk: 7.5, eu: '42', euNum: 42.0, cm: 26.5, jp: 265 },
    { us: 9.0, uk: 8.0, eu: '42.5', euNum: 42.5, cm: 27.0, jp: 270 },
    { us: 9.5, uk: 8.5, eu: '43.5', euNum: 43.5, cm: 27.5, jp: 275 },
    { us: 10.0, uk: 9.0, eu: '44', euNum: 44.0, cm: 28.0, jp: 280 },
    { us: 10.5, uk: 9.5, eu: '44.5', euNum: 44.5, cm: 28.25, jp: 283 },
    { us: 11.0, uk: 10.0, eu: '45', euNum: 45.0, cm: 28.5, jp: 285 },
    { us: 11.5, uk: 10.5, eu: '46', euNum: 46.0, cm: 29.0, jp: 290 },
    { us: 12.0, uk: 11.0, eu: '46.5', euNum: 46.5, cm: 29.5, jp: 295 },
    { us: 12.5, uk: 11.5, eu: '47', euNum: 47.0, cm: 30.0, jp: 300 },
    { us: 13.0, uk: 12.0, eu: '48', euNum: 48.0, cm: 30.5, jp: 305 },
    { us: 14.0, uk: 13.0, eu: '49', euNum: 49.0, cm: 31.0, jp: 310 },
  ];

  // Asics Women's: US W = US M + 1.5, UK = US W - 2.0
  const ASICS_WOMEN = [
    { us: 5.0, uk: 3.0, eu: '35.5', euNum: 35.5, cm: 22.0, jp: 220 },
    { us: 5.5, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.5, jp: 225 },
    { us: 6.0, uk: 4.0, eu: '37', euNum: 37.0, cm: 23.0, jp: 230 },
    { us: 6.5, uk: 4.5, eu: '37.5', euNum: 37.5, cm: 23.5, jp: 235 },
    { us: 7.0, uk: 5.0, eu: '38', euNum: 38.0, cm: 24.0, jp: 240 },
    { us: 7.5, uk: 5.5, eu: '39', euNum: 39.0, cm: 24.5, jp: 245 },
    { us: 8.0, uk: 6.0, eu: '39.5', euNum: 39.5, cm: 25.0, jp: 250 },
    { us: 8.5, uk: 6.5, eu: '40', euNum: 40.0, cm: 25.5, jp: 255 },
    { us: 9.0, uk: 7.0, eu: '40.5', euNum: 40.5, cm: 25.75, jp: 258 },
    { us: 9.5, uk: 7.5, eu: '41.5', euNum: 41.5, cm: 26.0, jp: 260 },
    { us: 10.0, uk: 8.0, eu: '42', euNum: 42.0, cm: 26.5, jp: 265 },
    { us: 10.5, uk: 8.5, eu: '42.5', euNum: 42.5, cm: 27.0, jp: 270 },
    { us: 11.0, uk: 9.0, eu: '43.5', euNum: 43.5, cm: 27.5, jp: 275 },
  ];

  // Asics Grade School: 3.5Y – 7Y
  const ASICS_GS = [
    { us: 3.5, uk: 2.5, eu: '35.5', euNum: 35.5, cm: 22.0, jp: 220 },
    { us: 4.0, uk: 3.0, eu: '36', euNum: 36.0, cm: 22.5, jp: 225 },
    { us: 4.5, uk: 3.5, eu: '37', euNum: 37.0, cm: 23.0, jp: 230 },
    { us: 5.0, uk: 4.0, eu: '37.5', euNum: 37.5, cm: 23.5, jp: 235 },
    { us: 5.5, uk: 4.5, eu: '38', euNum: 38.0, cm: 24.0, jp: 240 },
    { us: 6.0, uk: 5.0, eu: '39', euNum: 39.0, cm: 24.5, jp: 245 },
    { us: 6.5, uk: 5.5, eu: '39.5', euNum: 39.5, cm: 25.0, jp: 250 },
    { us: 7.0, uk: 6.0, eu: '40', euNum: 40.0, cm: 25.25, jp: 253 },
  ];

  // Salomon Men's / Unisex: francuska skala EU 1/3 i 2/3, UK = US M - 0.5
  const SALOMON_MEN = [
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.0, jp: 220 },
    { us: 4.5, uk: 4.0, eu: '36 2/3', euNum: 36.67, cm: 22.5, jp: 225 },
    { us: 5.0, uk: 4.5, eu: '37 1/3', euNum: 37.33, cm: 23.0, jp: 230 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.5, jp: 235 },
    { us: 6.0, uk: 5.5, eu: '38 2/3', euNum: 38.67, cm: 24.0, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39 1/3', euNum: 39.33, cm: 24.5, jp: 245 },
    { us: 7.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 25.0, jp: 250 },
    { us: 7.5, uk: 7.0, eu: '40 2/3', euNum: 40.67, cm: 25.5, jp: 255 },
    { us: 8.0, uk: 7.5, eu: '41 1/3', euNum: 41.33, cm: 26.0, jp: 260 },
    { us: 8.5, uk: 8.0, eu: '42', euNum: 42.0, cm: 26.5, jp: 265 },
    { us: 9.0, uk: 8.5, eu: '42 2/3', euNum: 42.67, cm: 27.0, jp: 270 },
    { us: 9.5, uk: 9.0, eu: '43 1/3', euNum: 43.33, cm: 27.5, jp: 275 },
    { us: 10.0, uk: 9.5, eu: '44', euNum: 44.0, cm: 28.0, jp: 280 },
    { us: 10.5, uk: 10.0, eu: '44 2/3', euNum: 44.67, cm: 28.5, jp: 285 },
    { us: 11.0, uk: 10.5, eu: '45 1/3', euNum: 45.33, cm: 29.0, jp: 290 },
    { us: 11.5, uk: 11.0, eu: '46', euNum: 46.0, cm: 29.5, jp: 295 },
    { us: 12.0, uk: 11.5, eu: '46 2/3', euNum: 46.67, cm: 30.0, jp: 300 },
    { us: 12.5, uk: 12.0, eu: '47 1/3', euNum: 47.33, cm: 30.5, jp: 305 },
    { us: 13.0, uk: 12.5, eu: '48', euNum: 48.0, cm: 31.0, jp: 310 },
    { us: 13.5, uk: 13.0, eu: '48 2/3', euNum: 48.67, cm: 31.5, jp: 315 },
    { us: 14.0, uk: 13.5, eu: '49 1/3', euNum: 49.33, cm: 32.0, jp: 320 },
  ];

  // Salomon Women's: US W = US M + 1.0, UK = US W - 1.5
  const SALOMON_WOMEN = [
    { us: 5.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.0, jp: 220 },
    { us: 5.5, uk: 4.0, eu: '36 2/3', euNum: 36.67, cm: 22.5, jp: 225 },
    { us: 6.0, uk: 4.5, eu: '37 1/3', euNum: 37.33, cm: 23.0, jp: 230 },
    { us: 6.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.5, jp: 235 },
    { us: 7.0, uk: 5.5, eu: '38 2/3', euNum: 38.67, cm: 24.0, jp: 240 },
    { us: 7.5, uk: 6.0, eu: '39 1/3', euNum: 39.33, cm: 24.5, jp: 245 },
    { us: 8.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 25.0, jp: 250 },
    { us: 8.5, uk: 7.0, eu: '40 2/3', euNum: 40.67, cm: 25.5, jp: 255 },
    { us: 9.0, uk: 7.5, eu: '41 1/3', euNum: 41.33, cm: 26.0, jp: 260 },
    { us: 9.5, uk: 8.0, eu: '42', euNum: 42.0, cm: 26.5, jp: 265 },
    { us: 10.0, uk: 8.5, eu: '42 2/3', euNum: 42.67, cm: 27.0, jp: 270 },
    { us: 10.5, uk: 9.0, eu: '43 1/3', euNum: 43.33, cm: 27.5, jp: 275 },
    { us: 11.0, uk: 9.5, eu: '44', euNum: 44.0, cm: 28.0, jp: 280 },
  ];

  // Salomon Junior / GS: 3Y – 7Y (EU 35 – 40)
  const SALOMON_GS = [
    { us: 3.0, uk: 2.5, eu: '35', euNum: 35.0, cm: 21.5, jp: 215 },
    { us: 3.5, uk: 3.0, eu: '35.5', euNum: 35.5, cm: 22.0, jp: 220 },
    { us: 4.0, uk: 3.5, eu: '36', euNum: 36.0, cm: 22.5, jp: 225 },
    { us: 4.5, uk: 4.0, eu: '36 2/3', euNum: 36.67, cm: 22.8, jp: 228 },
    { us: 5.0, uk: 4.5, eu: '37 1/3', euNum: 37.33, cm: 23.0, jp: 230 },
    { us: 5.5, uk: 5.0, eu: '38', euNum: 38.0, cm: 23.5, jp: 235 },
    { us: 6.0, uk: 5.5, eu: '38 2/3', euNum: 38.67, cm: 24.0, jp: 240 },
    { us: 6.5, uk: 6.0, eu: '39 1/3', euNum: 39.33, cm: 24.5, jp: 245 },
    { us: 7.0, uk: 6.5, eu: '40', euNum: 40.0, cm: 25.0, jp: 250 },
  ];

  const BRAND_MATRICES = {
    nike: {
      id: 'nike',
      label: 'Nike / Jordan',
      euScale: 'half',
      womenUsOffset: 1.5,
      menUkOffset: 1.0,
      gsMaxUs: 7.0,
      gsMaxEu: 40.0,
      notesPl: 'Standard 0.5 EU; WMNS = MENS + 1.5 US (US W 10 = EU 42, nie EU 44); GS kończy się na 7Y / EU 40.',
      men: NIKE_MEN,
      women: NIKE_WOMEN,
      gs: NIKE_GS,
    },
    adidas: {
      id: 'adidas',
      label: 'adidas',
      euScale: 'third',
      womenUsOffset: 1.0,
      menUkOffset: 0.5,
      gsMaxUs: 7.0,
      gsMaxEu: 40.0,
      notesPl: 'Skala EU 1/3 i 2/3 (US 10.5 = UK 10 = EU 44 2/3); WMNS = MENS + 1.0 US (UWAGA: inaczej niż Nike!).',
      men: ADIDAS_MEN,
      women: ADIDAS_WOMEN,
      gs: ADIDAS_GS,
    },
    new_balance: {
      id: 'new_balance',
      label: 'New Balance',
      euScale: 'half_nb',
      womenUsOffset: 1.5,
      menUkOffset: 0.5,
      gsMaxUs: 7.0,
      gsMaxEu: 40.0,
      notesPl: 'UK = US M - 0.5 (UK 9 = EU 43, podczas gdy w Nike UK 9 = EU 44!); pomija EU 41, 43.5 i 46.',
      men: NB_MEN,
      women: NB_WOMEN,
      gs: NB_GS,
    },
    asics: {
      id: 'asics',
      label: 'Asics',
      euScale: 'half_asics',
      womenUsOffset: 1.5,
      menUkOffset: 1.0,
      gsMaxUs: 7.0,
      gsMaxEu: 40.0,
      notesPl: 'Pomija EU 41, EU 43 oraz EU 45.5! US 9.5 = EU 43.5 (w Nike US 9.5 = EU 43).',
      men: ASICS_MEN,
      women: ASICS_WOMEN,
      gs: ASICS_GS,
    },
    salomon: {
      id: 'salomon',
      label: 'Salomon',
      euScale: 'third',
      womenUsOffset: 1.0,
      menUkOffset: 0.5,
      gsMaxUs: 7.0,
      gsMaxEu: 40.0,
      notesPl: 'Francuska skala EU 1/3 i 2/3 (US 9.5 = EU 43 1/3, US 10.5 = EU 44 2/3); WMNS = MENS + 1.0 US.',
      men: SALOMON_MEN,
      women: SALOMON_WOMEN,
      gs: SALOMON_GS,
    },
  };

  // ==========================================================================
  // 2. WYKRYWANIE MARKI, PŁCI (MENS / WMNS) ORAZ ROZMIARÓWKI GS / YOUTH
  // ==========================================================================

  const APPAREL_SIZES = new Set(['XXS', '2XS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', '2XL', '3XL']);

  // Znane prefiksy SKU GS/Youth (Nike / Jordan / New Balance / Asics)
  const GS_SKU_PATTERNS = [
    /^(?:CW1590|FB9109|FQ8249|408452|554725|553560|575441|FD1437|DM9652|DV5456|FQ7939|FQ8249|DZ5908|FJ3445)-\d{3}$/i,
    /^GC\d{3,4}[A-Z]{1,3}\d?$/i,      // New Balance Grade School (np. GC9060EC, GC550)
    /^1204A\d{3}-\d{3}$/i,             // Asics Grade School (1204A = Kids/GS vs 1201A Men / 1202A Women)
  ];

  // Znane prefiksy SKU Women's
  const WMNS_SKU_PATTERNS = [
    /^(?:DD1503|DD1873|DQ0231|FZ5246|AQ9129|FD0774|FZ3930)-\d{3}$/i,
    /^W\d{3,4}[A-Z]{1,3}\d?$/i,        // New Balance Women's (np. W990GL6)
    /^1202A\d{3}-\d{3}$/i,             // Asics Women's (1202A...)
  ];

  const GS_TEXT_RE = /(?:^|[^a-zA-Z0-9ąćęłńóśźż])(gs|td|ps|bg|bp|bt|grade\s*school|youth|big\s*kids?|little\s*kids?|kids?|junior|jr\.?|dzieci[eę]c\w*|m[łl]odzie[żz]ow\w*|ch[łl]opi[eę]c\w*|dziewcz[eę]c\w*|dla\s+dzieci)(?![a-zA-Z0-9ąćęłńóśźż])/i;
  const WMNS_TEXT_RE = /(?:^|[^a-zA-Z0-9ąćęłńóśźż])(wmns|women'?s?|womens|damski\w*|kobiety|kobiec\w*|female|dla\s+kobiet|\(w\))(?![a-zA-Z0-9ąćęłńóśźż])/i;
  const MENS_TEXT_RE = /(?:^|[^a-zA-Z0-9ąćęłńóśźż])(men'?s?|mens|m[eę]ski\w*|m[eę][żz]czy[zź]\w*|\(m\))(?![a-zA-Z0-9ąćęłńóśźż])/i;

  function safeStr(val, maxLen = 500) {
    if (val === null || val === undefined) return '';
    if (typeof val === 'object') return '';
    return String(val).replace(/\0/g, '').replace(/^\ufeff/, '').slice(0, maxLen);
  }

  function detectKnownBrand(brandRaw = '', { sku = '', title = '' } = {}) {
    const b = safeStr(brandRaw, 120).trim().toLowerCase();
    const t = safeStr(title, 240).toLowerCase();
    const s = safeStr(sku, 60).trim().toUpperCase();

    const check = (txt) => {
      if (!txt) return '';
      if (/\b(?:nike|jordan|air\s+jordan|jumpman|sb\s+dunk|dunk|air\s+force|air\s+max|vomero|cortez|shox)\b/i.test(txt)) return 'nike';
      if (/\b(?:adidas|yeezy|samba|gazelle|spezial|campus|superstar|stan\s+smith|ultraboost|sl\s*72)\b/i.test(txt)) return 'adidas';
      if (/\b(?:new\s*balance|\bnb\b|9060|1906r|2002r|550|530|990v\d|991v\d|992|993)\b/i.test(txt)) return 'new_balance';
      if (/\b(?:asics|gel[\s-]*(?:kayano|nyc|1130|quantum|nimbus|lyte|venture)|gt[\s-]*2160)\b/i.test(txt)) return 'asics';
      if (/\b(?:salomon|xt[\s-]*6|xt[\s-]*4|acs\s*pro|speedcross|xa\s*pro)\b/i.test(txt)) return 'salomon';
      return '';
    };

    if (b === 'nike' || b === 'jordan' || b === 'air jordan') return 'nike';
    if (b === 'adidas' || b === 'adidas originals') return 'adidas';
    if (b === 'new balance' || b === 'new_balance' || b === 'nb') return 'new_balance';
    if (b === 'asics') return 'asics';
    if (b === 'salomon') return 'salomon';

    const fromB = check(b);
    if (fromB) return fromB;

    // Detekcja z formatu SKU
    if (s) {
      if (/^\d{4}[A-Z]\d{3}-\d{3}$/.test(s)) return 'asics';
      if (/^L\d{8}$/.test(s)) return 'salomon';
      if (/^(?:[A-Z]{2}\d{4}-\d{3}|\d{6}-\d{3})$/.test(s)) return 'nike';
      if (/^(?:U|M|ML|MR|MT|MS|BB|W|WS|WL|CM|GC)\d{3,4}[A-Z]{1,3}\d?$/.test(s)) return 'new_balance';
      if (/^(?:[A-Z]{2}\d{4}|[A-Z]\d{5})$/.test(s)) return 'adidas';
    }

    const fromT = check(t);
    if (fromT) return fromT;

    return '';
  }

  function canonicalBrand(brandRaw = '', { sku = '', title = '' } = {}) {
    return detectKnownBrand(brandRaw, { sku, title }) || 'nike';
  }

  /**
   * Parsuje surowy token rozmiaru (np. "US 10.5", "US W 8.5", "6.5Y", "GS 6.5", "TD 10C", "UK 9", "44⅔", "27.5 CM", "JP 285", "EU 43 1/3", "L").
   */
  function parseRawSizeToken(rawInput) {
    const cleaned = safeStr(rawInput, 120)
      .replace(/⅓/g, ' 1/3')
      .replace(/⅔/g, ' 2/3')
      .replace(/½/g, '.5')
      .replace(/(\d{1,2})\s+1\/2\b/g, '$1.5')
      .replace(/\s+/g, ' ')
      .trim();

    if (!cleaned) {
      return { valid: false, system: 'unknown', value: null, euString: '', genderHint: '', isYouthToken: false, isApparel: false, raw: '' };
    }

    // Obsługa wielosegmentowego zapisu ("42 2/3 / Black", "US 9.5 / UK 7 / EU 41")
    // NIE rozbijaj ułamków 1/3 i 2/3! Preferuj jawne EU/EUR/FR jeśli obecne.
    let token = cleaned;
    if (token.includes('/') && !/^(?:(?:EU|EUR|FR)\s*)?\d{2}\s+[12]\/3(?:\s*(?:EU|EUR|FR))?$/i.test(token)) {
      const parts = token.split(/\s+\/\s+/).map((p) => p.trim()).filter(Boolean);
      const splitParts = parts.length > 1
        ? parts
        : (/[12]\/3/.test(token) ? [token] : token.split(/\s*\/\s*/).map((p) => p.trim()).filter(Boolean));
      const explicitEu = splitParts.find((p) => /^(?:EU|EUR|FR)\s*[:=]?\s*\d{2}|\d{2}(?:[.,]\d{1,2}|\s+[12]\/3)?\s*(?:EU|EUR|FR)$/i.test(p));
      const picked = explicitEu || splitParts.find((p) => /^(?:EU|EUR|FR|US|UK|CM|JP|M|W|Y|GS|TD|PS)?\s*\d|^(?:XXS|2XS|XS|S|M|L|XL|XXL|2XL|3XL)$/i.test(p));
      if (picked) token = picked;
    }

    // Zapis wieloregionowy po przecinku ("US9.0,EU42.5,UK8.0") -> preferuj jawne EU
    const multiEu = token.match(/(?:EU|EUR|FR)\s*[:=]?\s*(\d{2}(?:[.,]\d{1,2})?(?:\s+[12]\/3)?)/i);
    if (multiEu && token.includes(',')) {
      const euTok = multiEu[1].replace(',', '.').replace(/\s+/g, ' ').trim();
      const euNum = euTokenToNum(euTok);
      if (euNum !== null && euNum >= 16 && euNum <= 52) {
        return {
          valid: true,
          system: 'EU',
          value: euNum,
          euString: formatEuToken(euTok),
          genderHint: '',
          isYouthToken: euNum <= 35.0,
          isApparel: false,
          raw: cleaned,
        };
      }
    }

    const up = token.toUpperCase();
    // Odzież
    const appMatch = up.match(/^(?:(?:EU|INT|SIZE)\s*)?(XXS|2XS|XS|S|M|L|XL|XXL|2XL|3XL)$/);
    if (appMatch && APPAREL_SIZES.has(appMatch[1])) {
      return {
        valid: true,
        system: 'APPAREL',
        value: appMatch[1],
        euString: appMatch[1],
        genderHint: '',
        isYouthToken: false,
        isApparel: true,
        raw: cleaned,
      };
    }

    // Youth / GS / TD / PS tokeny: "6.5Y", "7Y", "US 6.5Y", "GS 6.5", "TD 10C", "PS 2Y", "12C", "5K"
    const mYouth = token.match(/^(?:(?:US|GS|TD|PS|YOUTH|KIDS)\s*)?(\d{1,2}(?:[.,]5)?)\s*([YC]|K)\b/i)
      || token.match(/^(?:GS|TD|PS|YOUTH|KIDS)\s*[:#-]?\s*(?:US\s*)?(\d{1,2}(?:[.,]5)?)$/i);
    if (mYouth) {
      const v = Number(mYouth[1].replace(',', '.'));
      const suffix = (mYouth[2] || '').toUpperCase();
      const isGs = suffix === 'Y' || /^GS\b/i.test(token);
      if (Number.isFinite(v) && v >= 1 && v <= 15) {
        return {
          valid: true,
          system: isGs ? 'US_GS' : 'US_KIDS',
          value: v,
          euString: '',
          genderHint: 'gs',
          isYouthToken: true,
          isApparel: false,
          raw: cleaned,
        };
      }
    }

    // Jawny ułamek EU ("44 2/3", "EU 43 1/3", "42 2/3 EU", "FR 42 2/3")
    const mEuFrac = token.match(/^(?:(?:EU|EUR|FR)\s*[:=]?\s*)?(\d{2})\s*([12]\/3)(?:\s*(?:EU|EUR|FR))?$/i);
    if (mEuFrac) {
      const base = Number(mEuFrac[1]);
      const frac = mEuFrac[2] === '1/3' ? 1 / 3 : 2 / 3;
      const euNum = Math.round((base + frac) * 100) / 100;
      if (euNum >= 16 && euNum <= 52) {
        return {
          valid: true,
          system: 'EU',
          value: euNum,
          euString: `${base} ${mEuFrac[2]}`,
          genderHint: '',
          isYouthToken: euNum <= 35.0,
          isApparel: false,
          raw: cleaned,
        };
      }
    }

    // Jawny prefiks EU / EUR / FR ("EU 43", "EUR 42.5", "EU 43.33", "43 EU")
    const mEu = token.match(/^(?:(?:EU|EUR|FR)\s*[:=]?\s*(\d{2}(?:[.,]\d{1,2})?)|(\d{2}(?:[.,]\d{1,2})?)\s*(?:EU|EUR|FR))$/i);
    if (mEu) {
      const v = Number((mEu[1] || mEu[2]).replace(',', '.'));
      if (Number.isFinite(v) && v >= 16 && v <= 52) {
        return {
          valid: true,
          system: 'EU',
          value: v,
          euString: formatEuNum(v),
          genderHint: '',
          isYouthToken: v <= 35.0,
          isApparel: false,
          raw: cleaned,
        };
      }
    }

    // Jawne US Women's ("US W 8.5", "USW 10", "W 8.5", "US 8.5 W", "8.5W", "8.5 US W")
    const mUsW = token.match(/^(?:US\s*W|W\s*US|WMNS\s*US|USW|W)\s*[:=]?\s*(\d{1,2}(?:[.,]\d)?)$/i)
      || token.match(/^(?:US\s*)?(\d{1,2}(?:[.,]\d)?)\s*(?:US\s*)?W$/i);
    if (mUsW) {
      const v = Number(mUsW[1].replace(',', '.'));
      if (Number.isFinite(v) && v >= 3 && v <= 16) {
        return {
          valid: true,
          system: 'US',
          value: v,
          euString: '',
          genderHint: 'women',
          isYouthToken: false,
          isApparel: false,
          raw: cleaned,
        };
      }
    }

    // Jawne US Men's ("US M 10.5", "USM 10", "M 9.5", "10.5M")
    const mUsM = token.match(/^(?:US\s*M|M\s*US|MENS\s*US|USM|M)\s*[:=]?\s*(\d{1,2}(?:[.,]\d)?)$/i)
      || token.match(/^(?:US\s*)?(\d{1,2}(?:[.,]\d)?)\s*(?:US\s*)?M$/i);
    if (mUsM) {
      const v = Number(mUsM[1].replace(',', '.'));
      if (Number.isFinite(v) && v >= 3 && v <= 18) {
        return {
          valid: true,
          system: 'US',
          value: v,
          euString: '',
          genderHint: 'men',
          isYouthToken: false,
          isApparel: false,
          raw: cleaned,
        };
      }
    }

    // Ogólne US ("US 10.5", "10.5 US")
    const mUs = token.match(/^(?:US\s*[:=]?\s*(\d{1,2}(?:[.,]\d)?)|(\d{1,2}(?:[.,]\d)?)\s*US)$/i);
    if (mUs) {
      const v = Number((mUs[1] || mUs[2]).replace(',', '.'));
      if (Number.isFinite(v) && v >= 3 && v <= 18) {
        return {
          valid: true,
          system: 'US',
          value: v,
          euString: '',
          genderHint: '',
          isYouthToken: false,
          isApparel: false,
          raw: cleaned,
        };
      }
    }

    // UK ("UK 9", "UK 8.5", "9 UK", "UK W 6")
    const mUkW = token.match(/^UK\s*W\s*[:=]?\s*(\d{1,2}(?:[.,]\d)?)$/i);
    if (mUkW) {
      const v = Number(mUkW[1].replace(',', '.'));
      if (Number.isFinite(v) && v >= 1 && v <= 16) {
        return { valid: true, system: 'UK', value: v, euString: '', genderHint: 'women', isYouthToken: false, isApparel: false, raw: cleaned };
      }
    }
    const mUk = token.match(/^(?:UK\s*[:=]?\s*(\d{1,2}(?:[.,]\d)?)|(\d{1,2}(?:[.,]\d)?)\s*UK)$/i);
    if (mUk) {
      const v = Number((mUk[1] || mUk[2]).replace(',', '.'));
      if (Number.isFinite(v) && v >= 1 && v <= 16) {
        return { valid: true, system: 'UK', value: v, euString: '', genderHint: '', isYouthToken: false, isApparel: false, raw: cleaned };
      }
    }

    // CM ("27.5 CM", "CM 28.5")
    const mCm = token.match(/^(?:CM\s*[:=]?\s*(\d{2}(?:[.,]\d{1,2})?)|(\d{2}(?:[.,]\d{1,2})?)\s*CM)$/i);
    if (mCm) {
      const v = Number((mCm[1] || mCm[2]).replace(',', '.'));
      if (Number.isFinite(v) && v >= 15 && v <= 35) {
        return { valid: true, system: 'CM', value: v, euString: '', genderHint: '', isYouthToken: v < 21.5, isApparel: false, raw: cleaned };
      }
    }

    // JP / MM ("JP 275", "285 JP", "275 mm")
    const mJp = token.match(/^(?:JP\s*[:=]?\s*(\d{3})|(\d{3})\s*(?:JP|MM))$/i);
    if (mJp) {
      const v = Number(mJp[1] || mJp[2]);
      if (Number.isFinite(v) && v >= 150 && v <= 350) {
        return { valid: true, system: 'JP', value: v, euString: '', genderHint: '', isYouthToken: v < 215, isApparel: false, raw: cleaned };
      }
    }

    // Czysta liczba ("43", "44.5", "44.67", "10.5")
    const mPlain = token.match(/^(\d{1,2}(?:[.,]\d{1,2})?)$/);
    if (mPlain) {
      const v = Number(mPlain[1].replace(',', '.'));
      if (Number.isFinite(v)) {
        if (v >= 34 && v <= 52) {
          return { valid: true, system: 'EU', value: v, euString: formatEuNum(v), genderHint: '', isYouthToken: v <= 35.0, isApparel: false, raw: cleaned };
        }
        if (v >= 16 && v < 34) {
          return { valid: true, system: 'EU', value: v, euString: formatEuNum(v), genderHint: 'gs', isYouthToken: true, isApparel: false, raw: cleaned };
        }
        if (v >= 3.5 && v <= 15) {
          return { valid: true, system: 'US', value: v, euString: '', genderHint: '', isYouthToken: false, isApparel: false, raw: cleaned };
        }
      }
    }

    return { valid: false, system: 'unknown', value: null, euString: '', genderHint: '', isYouthToken: false, isApparel: false, raw: cleaned };
  }

  function formatEuNum(n) {
    if (!Number.isFinite(n)) return '';
    return Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : String(Math.round(n * 10) / 10);
  }

  function formatEuToken(tok) {
    const s = String(tok || '').replace(',', '.').replace(/\s+/g, ' ').trim();
    if (/^\d{2}\s+[12]\/3$/.test(s)) return s;
    const n = Number(s);
    return Number.isFinite(n) ? formatEuNum(n) : s;
  }

  function euTokenToNum(tok) {
    const s = String(tok || '').replace(',', '.').replace(/\s+/g, ' ').trim();
    const mf = s.match(/^(\d{2})\s+([12])\/3$/);
    if (mf) return Math.round((Number(mf[1]) + Number(mf[2]) / 3) * 100) / 100;
    const n = Number(s);
    return Number.isFinite(n) ? n : null;
  }

  /**
   * Wykrywa płeć (men / women / unisex) i czy oferta należy do rozmiarówki GS/Youth.
   */
  function detectGenderAndYouth({ gender = '', title = '', sku = '', size = '', parsedSize = null } = {}) {
    const p = parsedSize || parseRawSizeToken(size);
    const cleanSku = safeStr(sku, 60).trim().toUpperCase();
    const cleanTitle = safeStr(title, 300);
    const cleanSize = safeStr(size, 120);
    const gRaw = safeStr(gender, 30).trim().toLowerCase();

    const youthReasons = [];
    if (p.isYouthToken) youthReasons.push(`size_token:${p.raw}`);
    if (cleanSku && GS_SKU_PATTERNS.some((rx) => rx.test(cleanSku))) youthReasons.push(`gs_sku:${cleanSku}`);
    const mGsText = `${cleanTitle} ${cleanSize}`.match(GS_TEXT_RE);
    if (mGsText) youthReasons.push(`gs_title:${mGsText[1].toLowerCase()}`);
    if (['gs', 'youth', 'kids', 'jr', 'td', 'ps'].includes(gRaw)) youthReasons.push(`explicit_gender:${gRaw}`);

    const isYouthGS = youthReasons.length > 0;

    // Rozpoznanie Women's vs Men's
    let resolvedGender = 'unisex';
    let genderSource = 'default';

    if (isYouthGS) {
      resolvedGender = 'gs';
      genderSource = youthReasons[0];
    } else if (p.genderHint === 'women') {
      resolvedGender = 'women';
      genderSource = 'size_token_W';
    } else if (p.genderHint === 'men') {
      resolvedGender = 'men';
      genderSource = 'size_token_M';
    } else if (['w', 'f', 'women', 'woman', 'female', 'wmns', 'damskie', 'kobiety'].includes(gRaw)) {
      resolvedGender = 'women';
      genderSource = 'explicit_gender';
    } else if (['m', 'men', 'man', 'male', 'mens', 'meskie', 'męskie'].includes(gRaw)) {
      resolvedGender = 'men';
      genderSource = 'explicit_gender';
    } else if (cleanSku && WMNS_SKU_PATTERNS.some((rx) => rx.test(cleanSku))) {
      resolvedGender = 'women';
      genderSource = `wmns_sku:${cleanSku}`;
    } else if (WMNS_TEXT_RE.test(cleanTitle)) {
      resolvedGender = 'women';
      genderSource = 'title_wmns';
    } else if (MENS_TEXT_RE.test(cleanTitle)) {
      resolvedGender = 'men';
      genderSource = 'title_mens';
    }

    return {
      gender: resolvedGender,
      genderShort: resolvedGender === 'women' ? 'w' : (resolvedGender === 'men' ? 'm' : (resolvedGender === 'gs' ? 'gs' : 'u')),
      isYouthGS,
      youthReasons,
      genderSource,
    };
  }

  // ==========================================================================
  // 3. SILNIK KONWERSJI PER MARKA (US / UK / EU / CM / JP)
  // ==========================================================================

  function findClosestEntry(table, field, targetVal, maxDelta) {
    if (!Array.isArray(table) || !Number.isFinite(targetVal)) return null;
    // Najpierw dokładne trafienie
    const exact = table.find((row) => Math.abs(row[field] - targetVal) < 1e-6);
    if (exact) return { entry: exact, exact: true, delta: 0 };

    let best = null;
    let bestDiff = Infinity;
    for (const row of table) {
      const diff = Math.abs(row[field] - targetVal);
      if (diff < bestDiff - 1e-9 || (Math.abs(diff - bestDiff) < 1e-9 && best && row[field] > best[field])) {
        bestDiff = diff;
        best = row;
      }
    }
    if (best && bestDiff <= maxDelta) {
      return { entry: best, exact: false, delta: Math.round(bestDiff * 100) / 100 };
    }
    return null;
  }

  function findByEu(table, euString, euNum) {
    if (!Array.isArray(table)) return null;
    const norm = formatEuToken(euString);
    const exactStr = table.find((r) => r.eu === norm);
    if (exactStr) return { entry: exactStr, exact: true, delta: 0 };
    if (Number.isFinite(euNum)) {
      return findClosestEntry(table, 'euNum', euNum, 0.55);
    }
    return null;
  }

  /**
   * Główna funkcja konwersji rozmiaru z uwzględnieniem specyfiki marki i płci (MENS / WMNS / GS).
   */
  function convertSize(rawSize, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const parsed = parseRawSizeToken(rawSize);
    const hasExplicitBrandHint = Boolean(safeStr(safeOpts.brand, 60).trim() || safeStr(safeOpts.sku, 60).trim() || safeStr(safeOpts.title, 200).trim());
    const brandId = (!hasExplicitBrandHint && parsed.system === 'EU' && /\b[12]\/3$/.test(parsed.euString))
      ? 'adidas'
      : canonicalBrand(safeOpts.brand, { sku: safeOpts.sku, title: safeOpts.title });
    const matrix = BRAND_MATRICES[brandId] || BRAND_MATRICES.nike;
    const gy = detectGenderAndYouth({
      gender: safeOpts.gender,
      title: safeOpts.title,
      sku: safeOpts.sku,
      size: rawSize,
      parsedSize: parsed,
    });

    const warningsPl = [];

    if (!parsed.valid) {
      return {
        valid: false,
        brand: brandId,
        brandLabel: matrix.label,
        gender: gy.gender,
        genderShort: gy.genderShort,
        isYouthGS: gy.isYouthGS,
        isApparel: false,
        inputSystem: parsed.system,
        inputRaw: parsed.raw,
        eu: '',
        euNum: null,
        us: null,
        uk: null,
        cm: null,
        jp: null,
        exactMatch: false,
        gsOutOfRange: false,
        mensShiftWarningPl: '',
        warningsPl: parsed.raw ? [`Nie rozpoznano formatu rozmiaru: "${parsed.raw}".`] : [],
      };
    }

    if (parsed.isApparel) {
      return {
        valid: true,
        brand: brandId,
        brandLabel: matrix.label,
        gender: gy.gender,
        genderShort: gy.genderShort,
        isYouthGS: gy.isYouthGS,
        isApparel: true,
        inputSystem: 'APPAREL',
        inputRaw: parsed.raw,
        eu: parsed.euString,
        euNum: null,
        us: null,
        uk: null,
        cm: null,
        jp: null,
        exactMatch: true,
        gsOutOfRange: false,
        mensShiftWarningPl: '',
        warningsPl: [],
      };
    }

    const tableKey = gy.isYouthGS ? 'gs' : (gy.gender === 'women' ? 'women' : 'men');
    const table = matrix[tableKey] || matrix.men;

    let match = null;
    let gsOutOfRange = false;

    if (parsed.system === 'US_KIDS') {
      // Rozmiary dziecięce TD/PS (np. 12C, 5K -> poniżej 3.5Y, EU < 35)
      warningsPl.push(`Rozmiar dziecięcy (${parsed.raw} — TD/PS): poza dorosłym rynkiem resellu!`);
      return {
        valid: true,
        brand: brandId,
        brandLabel: matrix.label,
        gender: 'gs',
        genderShort: 'gs',
        isYouthGS: true,
        isApparel: false,
        inputSystem: 'US_KIDS',
        inputRaw: parsed.raw,
        eu: '',
        euNum: null,
        us: parsed.value,
        uk: null,
        cm: null,
        jp: null,
        exactMatch: false,
        gsOutOfRange: false,
        mensShiftWarningPl: '',
        warningsPl,
      };
    }

    if (parsed.system === 'EU') {
      if (gy.isYouthGS && parsed.value > matrix.gsMaxEu + 0.05) {
        gsOutOfRange = true;
        warningsPl.push(`UWAGA: ${matrix.label} GS kończy się na ${matrix.gsMaxUs}Y (EU ${matrix.gsMaxEu}) — rozmiar EU ${parsed.euString} nie istnieje w oryginalnej rozmiarówce GS!`);
      }
      match = findByEu(table, parsed.euString, parsed.value);
      // Jeśli EU nie było w GS (np. EU 42), znajdź najbliższy w tabeli men dla referencji US/UK, ale zachowaj flagę gsOutOfRange
      if (!match && tableKey === 'gs') {
        match = findByEu(matrix.men, parsed.euString, parsed.value);
      }
      if (!match) {
        // Zachowaj przynajmniej podane EU jeśli mieści się w zakresie butów
        return {
          valid: true,
          brand: brandId,
          brandLabel: matrix.label,
          gender: gy.gender,
          genderShort: gy.genderShort,
          isYouthGS: gy.isYouthGS,
          isApparel: false,
          inputSystem: 'EU',
          inputRaw: parsed.raw,
          eu: parsed.euString,
          euNum: parsed.value,
          us: null,
          uk: null,
          cm: null,
          jp: null,
          exactMatch: false,
          gsOutOfRange,
          mensShiftWarningPl: '',
          warningsPl,
        };
      }
      // Jeśli marka ma skalę 1/3 (adidas/Salomon), a wejście to np. "44.5" -> ostrzeż o zaokrągleniu
      if (!match.exact && (brandId === 'adidas' || brandId === 'salomon')) {
        warningsPl.push(`${matrix.label} używa skali 1/3 i 2/3 — "${parsed.euString}" zmapowano do najbliższego oficjalnego EU ${match.entry.eu}.`);
      } else if (!match.exact && (brandId === 'asics' || brandId === 'new_balance')) {
        warningsPl.push(`${matrix.label} pomija rozmiar EU ${parsed.euString} w oficjalnej tabeli — najbliższy odpowiednik to EU ${match.entry.eu}.`);
      }
    } else if (parsed.system === 'US' || parsed.system === 'US_GS') {
      if (gy.isYouthGS && parsed.value > matrix.gsMaxUs + 0.05) {
        gsOutOfRange = true;
        warningsPl.push(`UWAGA: ${matrix.label} GS kończy się na ${matrix.gsMaxUs}Y (EU ${matrix.gsMaxEu}) — rozmiar ${parsed.value}Y jest spoza skali GS!`);
      }
      match = findClosestEntry(table, 'us', parsed.value, 0.26);
    } else if (parsed.system === 'UK') {
      // Uwaga na duplikat UK 6 w Nike Men (US 6.5 EU 39 vs US 7 EU 40): preferuj wyższy EU 40 jak w standardzie sklepowym Nike
      if (brandId === 'nike' && tableKey === 'men' && Math.abs(parsed.value - 6.0) < 1e-6) {
        const row40 = table.find((r) => r.eu === '40');
        match = row40 ? { entry: row40, exact: true, delta: 0 } : findClosestEntry(table, 'uk', parsed.value, 0.26);
      } else {
        match = findClosestEntry(table, 'uk', parsed.value, 0.26);
      }
    } else if (parsed.system === 'CM') {
      match = findClosestEntry(table, 'cm', parsed.value, 0.35);
      // Fallback na JP/10 dla adidas (gdzie użytkownicy wpisują "28.5 CM" mając na myśli metkę JP 285)
      if (!match && brandId === 'adidas') {
        match = findClosestEntry(table, 'jp', parsed.value * 10, 3.5);
      }
    } else if (parsed.system === 'JP') {
      match = findClosestEntry(table, 'jp', parsed.value, 3.5);
    }

    if (!match) {
      return {
        valid: false,
        brand: brandId,
        brandLabel: matrix.label,
        gender: gy.gender,
        genderShort: gy.genderShort,
        isYouthGS: gy.isYouthGS,
        isApparel: false,
        inputSystem: parsed.system,
        inputRaw: parsed.raw,
        eu: '',
        euNum: null,
        us: parsed.system.startsWith('US') ? parsed.value : null,
        uk: parsed.system === 'UK' ? parsed.value : null,
        cm: parsed.system === 'CM' ? parsed.value : null,
        jp: parsed.system === 'JP' ? parsed.value : null,
        exactMatch: false,
        gsOutOfRange,
        mensShiftWarningPl: '',
        warningsPl: [...warningsPl, `Rozmiar ${parsed.raw} poza oficjalną tabelą ${matrix.label} (${tableKey}).`],
      };
    }

    const row = match.entry;
    // Jeśli użytkownik podał jawnie EU (np. "44" dla Nike lub "43" dla Asics), dla dokładnych trafień użyj row.eu;
    // dla przybliżonych EU spoza tabeli (np. "43" dla Asics) użyj oficjalnego row.eu aby nie dublować nieistniejącego EU.
    const outEu = row.eu;
    const outEuNum = row.euNum;

    // Ostrzeżenie przed pomyłką WMNS vs MENS (kiedy wejście jest w US Women's)
    let mensShiftWarningPl = '';
    if (tableKey === 'women' && parsed.system === 'US') {
      const mensSameUs = findClosestEntry(matrix.men, 'us', parsed.value, 0.26);
      if (mensSameUs && mensSameUs.entry.eu !== outEu) {
        mensShiftWarningPl = `${matrix.label} WMNS US ${parsed.value} = EU ${outEu} (przesunięcie +${matrix.womenUsOffset} US vs MENS, gdzie US ${parsed.value} to EU ${mensSameUs.entry.eu})!`;
        warningsPl.push(mensShiftWarningPl);
      }
    }

    if (gy.isYouthGS && !gsOutOfRange) {
      warningsPl.push(`Rozmiarówka GS / Youth (${row.us}Y = EU ${outEu}): niższa wartość rynkowa i popyt niż dorosłe WMNS/MENS — nie porównuj z cenami dorosłymi!`);
    }

    return {
      valid: true,
      brand: brandId,
      brandLabel: matrix.label,
      gender: gy.gender,
      genderShort: gy.genderShort,
      isYouthGS: gy.isYouthGS,
      isApparel: false,
      inputSystem: parsed.system,
      inputRaw: parsed.raw,
      eu: outEu,
      euNum: outEuNum,
      us: row.us,
      usLabel: tableKey === 'gs' ? `${row.us}Y` : (tableKey === 'women' ? `US W ${row.us}` : `US ${row.us}`),
      uk: row.uk,
      cm: row.cm,
      jp: row.jp,
      exactMatch: match.exact,
      gsOutOfRange,
      mensShiftWarningPl,
      warningsPl,
    };
  }

  /**
   * Skrót zwracający znormalizowany rozmiar EU dla danej marki i płci ("" jeśli nieprawidłowy).
   */
  function normalizeSizeToEu(rawSize, opts = {}) {
    const res = convertSize(rawSize, opts);
    return res.valid ? res.eu : '';
  }

  /**
   * Brand-aware klasyfikacja płynności rozmiaru: HOT / MID / BRICK / YOUTH_GS.
   * Zapobiega dwóm najdroższym błędom w resellu:
   *   1. Myleniu rozmiarów GS/Youth (EU 38–40, 5.5Y–7Y) z dorosłymi HOT WMNS.
   *   2. Myleniu przesunięcia US WMNS (+1.5 Nike vs +1.0 adidas) oraz UK NB (-0.5) vs Nike (-1.0).
   */
  function classifyBrandSizeLiquidity(rawSize, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const category = String(safeOpts.category || 'footwear').toLowerCase();
    const conv = convertSize(rawSize, safeOpts);

    const LABELS = {
      HOT: 'HOT (szybka rotacja)',
      MID: 'MID (umiarkowana rotacja)',
      BRICK: 'BRICK (wolna rotacja — wymaga głębokiej przeceny)',
      YOUTH_GS: 'GS / YOUTH (pułapka rozmiarówki młodzieżowej — niższa cena resellu!)',
    };
    const DAYS = { HOT: 5, MID: 14, BRICK: 50, YOUTH_GS: 35 };

    if (!conv.valid) {
      return {
        sizeNormalized: safeStr(rawSize, 40).trim().toUpperCase(),
        sizeEuNum: null,
        brand: conv.brand,
        brandLabel: conv.brandLabel,
        gender: conv.gender,
        genderShort: conv.genderShort,
        isYouthGS: conv.isYouthGS,
        tier: conv.isYouthGS ? 'BRICK' : 'MID',
        liquidityCode: conv.isYouthGS ? 'YOUTH_GS' : 'MID',
        labelPl: conv.isYouthGS ? LABELS.YOUTH_GS : LABELS.MID,
        estSellDays: conv.isYouthGS ? DAYS.YOUTH_GS : DAYS.MID,
        conversion: conv,
        warningsPl: conv.warningsPl,
      };
    }

    // Pułapka GS / Youth — NIGDY nie oznaczaj jako dorosły HOT (również dla odzieży dziecięcej/młodzieżowej)!
    if (conv.isYouthGS) {
      return {
        sizeNormalized: conv.eu || conv.inputRaw,
        sizeEuNum: conv.euNum,
        brand: conv.brand,
        brandLabel: conv.brandLabel,
        gender: 'gs',
        genderShort: 'gs',
        isYouthGS: true,
        tier: 'BRICK',
        liquidityCode: 'YOUTH_GS',
        labelPl: LABELS.YOUTH_GS,
        estSellDays: DAYS.YOUTH_GS,
        conversion: conv,
        warningsPl: conv.warningsPl,
      };
    }

    if (conv.isApparel || category === 'apparel') {
      const sz = conv.eu;
      let tier = 'BRICK';
      if (['M', 'L', 'XL'].includes(sz)) tier = 'HOT';
      else if (['S', 'XXL', '2XL'].includes(sz)) tier = 'MID';
      return {
        sizeNormalized: sz,
        sizeEuNum: null,
        brand: conv.brand,
        brandLabel: conv.brandLabel,
        gender: conv.gender,
        genderShort: conv.genderShort,
        isYouthGS: conv.isYouthGS,
        tier,
        liquidityCode: tier,
        labelPl: LABELS[tier],
        estSellDays: DAYS[tier],
        conversion: conv,
        warningsPl: conv.warningsPl,
      };
    }

    const eu = conv.euNum;
    const g = conv.genderShort;
    let tier = 'BRICK';

    if (eu !== null) {
      if (g === 'w') {
        // Damskie HOT: EU 37.5 – 40 2/3 (37.5 – 40.7), MID: 36.5 – 37.33 oraz 41 – 42
        if (eu >= 37.3 && eu <= 40.7) tier = 'HOT';
        else if ((eu >= 36.5 - 1e-6 && eu < 37.3) || (eu > 40.7 && eu <= 42.1)) tier = 'MID';
      } else if (g === 'm') {
        // Męskie HOT: EU 42 – 45 1/3 (42.0 – 45.4), MID: 40 – 41.5 oraz 45.5 – 46 2/3
        if (eu >= 42.0 - 1e-6 && eu <= 45.4) tier = 'HOT';
        else if ((eu >= 40.0 - 1e-6 && eu < 42.0) || (eu > 45.4 && eu <= 46.7)) tier = 'MID';
      } else {
        // Unisex HOT: 37.5–40 2/3 oraz 42–45 1/3
        if ((eu >= 37.3 && eu <= 40.7) || (eu >= 42.0 - 1e-6 && eu <= 45.4)) tier = 'HOT';
        else if ((eu >= 36.5 - 1e-6 && eu < 37.3) || (eu > 40.7 && eu < 42.0) || (eu > 45.4 && eu <= 46.7)) tier = 'MID';
      }
    } else {
      tier = 'MID';
    }

    return {
      sizeNormalized: conv.eu,
      sizeEuNum: conv.euNum,
      brand: conv.brand,
      brandLabel: conv.brandLabel,
      gender: conv.gender,
      genderShort: conv.genderShort,
      isYouthGS: false,
      tier,
      liquidityCode: tier,
      labelPl: LABELS[tier],
      estSellDays: DAYS[tier],
      conversion: conv,
      warningsPl: conv.warningsPl,
    };
  }

  /**
   * Porównuje ten sam rozmiar wejściowy (np. "US 10.5", "UK 9", "US W 8") między wszystkimi 5 matrycami marek.
   */
  function compareBrandEquivalent(rawSize, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const gender = safeOpts.gender || 'men';
    const out = {};
    for (const brandId of Object.keys(BRAND_MATRICES)) {
      const c = convertSize(rawSize, { brand: brandId, gender });
      out[brandId] = {
        brandLabel: c.brandLabel,
        valid: c.valid,
        eu: c.eu,
        us: c.us,
        uk: c.uk,
        cm: c.cm,
        jp: c.jp,
      };
    }
    return out;
  }

  function getBrandMatrix(brandRaw = 'nike') {
    const id = canonicalBrand(brandRaw);
    return BRAND_MATRICES[id] || BRAND_MATRICES.nike;
  }

  return {
    BRAND_MATRICES,
    detectKnownBrand,
    canonicalBrand,
    parseRawSizeToken,
    detectGenderAndYouth,
    convertSize,
    normalizeSizeToEu,
    classifyBrandSizeLiquidity,
    compareBrandEquivalent,
    getBrandMatrix,
  };
});

// Tryb CLI:
// node scripts/brand_size_matrix.js --size "US 10.5" --brand adidas
// node scripts/brand_size_matrix.js --compare "UK 9" --gender men
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const compareVal = get('--compare', '');
  if (compareVal) {
    console.log(JSON.stringify(api.compareBrandEquivalent(compareVal, { gender: get('--gender', 'men') }), null, 2));
    process.exit(0);
  }
  const sizeVal = get('--size', '');
  if (!sizeVal) {
    console.log('Użycie: node scripts/brand_size_matrix.js --size "US 10.5" [--brand nike|adidas|new_balance|asics|salomon] [--gender men|women|gs] [--sku <SKU>] [--title "<tytuł>"]');
    console.log('   lub: node scripts/brand_size_matrix.js --compare "UK 9" [--gender men|women]');
    process.exit(0);
  }
  console.log(JSON.stringify(api.classifyBrandSizeLiquidity(sizeVal, {
    brand: get('--brand', ''),
    gender: get('--gender', ''),
    sku: get('--sku', ''),
    title: get('--title', ''),
  }), null, 2));
}
