/**
 * YU Mart — Puppeteer broadcast for customers outside 24h window
 * Opens each conversation via direct URL in Business Suite inbox, sends image + message
 */

const puppeteer = require('puppeteer');
const fs = require('fs');
const path = require('path');

const COOKIES_FILE = '/home/claude/fb_cookies_vps.json';
const IMAGE_PATH = path.join(__dirname, 'yumart_dhc.jpg');
const LOG_FILE = '/home/claude/yumart_puppeteer.log';
const SENT_FILE = '/home/claude/yumart_puppeteer_sent.json';
const FAILED_FILE = '/home/claude/yumart_api_failed.json';

const APP_TOKEN = 'EAARh8PBSStQBRG8kO3uKw0aSz8bkIcWtJEsJT6JZBrHIVaZB85wrcCZBwS8kJT3KLB9DRMyZBxuc6fo6ddRrOeyKWBMhJr8TUsq2cdI175x6n4bZAI21jNn1OJpj7NJlWD2D7Ql4ZCNdwmuKyOuB565ojNR7KCXAsU862TZAblNCPIdX07NKVl0VbaGdzlcgNFE';

const PAGES = [
  { id: '390260314507146', name: 'YU Mart (1)' },
  { id: '318651895145855', name: 'YU mart (2)' },
];

const MESSAGES = [
  'Chị ơi lâu rồi không thấy ghé 😊 YU Mart vừa mở nhóm Zalo riêng cho khách thân, nhắn mời chị vào luôn.\n\nTuần này ai vào nhóm mua Son DHC Lip Cream được 85k — trong cửa hàng đang 120k. Nhóm còn có deal sớm, hàng mới về thông báo trước khi đăng page.\n\nChị vào nhóm tại đây nha: https://zalo.me/g/8ssm4indrpeswwsjcsow 🌸',
  'Chị ơi YU Mart mở nhóm Zalo VIP rồi — nhắn riêng mời chị vào vì hay ghé bên mình 🙏\n\nTrong nhóm được mua Son Dưỡng DHC Lip Cream Nhật giá 85k, ngoài này 120k. Tuần này thôi nha chị, lấy số lượng có hạn.\n\nNgoài ra nhóm hay có flash sale riêng, hàng mới về YU Mart báo trước luôn. Link đây chị ơi: https://zalo.me/g/8ssm4indrpeswwsjcsow',
  'Chào chị, YU Mart nhắn thăm 😄 Vừa tạo nhóm Zalo riêng cho khách thân — deal không đăng ngoài, chỉ báo trong nhóm thôi.\n\nĐang có Son DHC Lip Cream Nhật xịn, nhóm mua 85k, cửa hàng 120k. Hết tuần này là hết giá này rồi chị ơi.\n\nLink vào nhóm nè chị: https://zalo.me/g/8ssm4indrpeswwsjcsow 🌸',
  'Chị ơi YU Mart mở nhóm Zalo VIP rồi nè! Mời chị vào vì hay ủng hộ bên mình 😊\n\nVào nhóm tuần này được mua Son Dưỡng DHC Lip Cream Nhật 85k luôn — cửa hàng đang 120k. Còn được báo hàng mới, flash sale riêng trước cả page.\n\nChị vào đây nha: https://zalo.me/g/8ssm4indrpeswwsjcsow',
  'Chị có hay dùng son dưỡng không ạ? 🌸 YU Mart đang có Son DHC Lip Cream Nhật nội địa chuẩn — khách trong nhóm Zalo VIP mua 85k, ngoài cửa hàng 120k.\n\nNhắn mời chị vì hay ghé YU Mart. Nhóm có deal riêng, hàng về thông báo sớm, thỉnh thoảng flash sale không đăng public.\n\nCòn chỗ tuần này thôi nha chị, link đây: https://zalo.me/g/8ssm4indrpeswwsjcsow 😊',
];

const TELEGRAM_BOT_TOKEN = '8608385434:AAGIMcYs_sN8zpaJoXh7npSY7IcSUZ3w9Ac';
const TELEGRAM_CHAT_ID = '7626448242';

function log(msg) {
  const line = `[${new Date().toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}] ${msg}`;
  console.log(line);
  fs.appendFileSync(LOG_FILE, line + '\n');
}

function delay(ms) { return new Promise(r => setTimeout(r, ms)); }
function randomDelay(min, max) { return delay((Math.random() * (max - min) + min) * 1000); }
function randomMessage() { return MESSAGES[Math.floor(Math.random() * MESSAGES.length)]; }

function loadSent() {
  try { return JSON.parse(fs.readFileSync(SENT_FILE, 'utf8')); } catch { return []; }
}
function saveSent(list) { fs.writeFileSync(SENT_FILE, JSON.stringify(list)); }

async function notifyTelegram(msg) {
  try {
    await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: TELEGRAM_CHAT_ID, text: msg }),
    });
  } catch {}
}

async function getConversations(pageId, days = 180) {
  // Get page token
  const tokenResp = await fetch(`https://graph.facebook.com/v21.0/${pageId}?fields=access_token&access_token=${APP_TOKEN}`);
  const tokenData = await tokenResp.json();
  const pageToken = tokenData.access_token;

  const since = new Date(Date.now() - days * 86400000);
  const convs = [];
  let url = `https://graph.facebook.com/v21.0/${pageId}/conversations?access_token=${pageToken}&fields=id,participants,updated_time&limit=100`;

  while (url) {
    const resp = await fetch(url);
    const data = await resp.json();

    for (const c of (data.data || [])) {
      const updated = new Date(c.updated_time);
      if (updated < since) return convs;

      for (const p of (c.participants?.data || [])) {
        if (p.id !== pageId) {
          convs.push({ psid: p.id, name: p.name, threadId: c.id, updated: c.updated_time });
        }
      }
    }

    url = data.paging?.next || null;
  }
  return convs;
}

async function sendMessageInConversation(page, psid, pageId) {
  // Open conversation directly via Business Suite URL
  const url = `https://business.facebook.com/latest/inbox/all?asset_id=${pageId}&selected_item_id=${psid}`;

  try {
    await page.goto(url, { waitUntil: 'networkidle2', timeout: 30000 });
    await randomDelay(3, 5);

    // Wait for message input to appear
    const inputSelector = '[role="textbox"][contenteditable="true"], div[aria-label*="Aa"], div[aria-label*="message"], div[aria-label*="tin nhắn"]';
    await page.waitForSelector(inputSelector, { timeout: 15000 });

    // Upload image
    if (fs.existsSync(IMAGE_PATH)) {
      const fileInputs = await page.$$('input[type="file"]');
      for (const fi of fileInputs) {
        const accept = await fi.evaluate(el => el.getAttribute('accept') || '');
        if (accept.includes('image') || accept.includes('*')) {
          await fi.uploadFile(IMAGE_PATH);
          await randomDelay(3, 5);
          // Send image by pressing Enter or clicking send
          const sendBtn = await page.$('[aria-label*="Gửi"], [aria-label*="Send"], [data-testid*="send"]');
          if (sendBtn) {
            await sendBtn.click();
          } else {
            await page.keyboard.press('Enter');
          }
          await randomDelay(2, 3);
          break;
        }
      }
    }

    // Find input again after image send
    const msgInput = await page.$(inputSelector);
    if (!msgInput) {
      return { success: false, error: 'No input after image' };
    }

    // Type message
    const msg = randomMessage();
    await msgInput.click();
    await delay(500);

    // Type with Shift+Enter for newlines
    const lines = msg.split('\n');
    for (let i = 0; i < lines.length; i++) {
      if (i > 0) {
        await page.keyboard.down('Shift');
        await page.keyboard.press('Enter');
        await page.keyboard.up('Shift');
      }
      if (lines[i]) {
        await page.keyboard.type(lines[i], { delay: 3 });
      }
    }
    await delay(1000);

    // Send
    const sendBtn = await page.$('[aria-label*="Gửi"], [aria-label*="Send"], [data-testid*="send"]');
    if (sendBtn) {
      await sendBtn.click();
    } else {
      await page.keyboard.press('Enter');
    }
    await randomDelay(2, 3);

    return { success: true };
  } catch (err) {
    return { success: false, error: err.message.substring(0, 100) };
  }
}

async function main() {
  const args = process.argv.slice(2);
  const maxPerPage = parseInt(args[0]) || 500;
  const startFrom = parseInt(args[1]) || 0;

  log('🚀 Starting Puppeteer Broadcast...');
  log(`Max: ${maxPerPage} per page, starting from index ${startFrom}`);

  const browser = await puppeteer.launch({
    headless: 'new',
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
  });

  const page = await browser.newPage();
  await page.setUserAgent('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36');
  await page.setViewport({ width: 1366, height: 768 });

  // Load cookies
  const cookies = JSON.parse(fs.readFileSync(COOKIES_FILE, 'utf8'));
  await page.setCookie(...cookies);

  // Test login
  await page.goto('https://business.facebook.com/', { waitUntil: 'networkidle2', timeout: 30000 });
  const loginOk = !page.url().includes('login');
  log(`Login: ${loginOk ? '✅' : '❌'} (${page.url().substring(0, 60)})`);
  if (!loginOk) {
    log('❌ Not logged in. Need fresh cookies.');
    await browser.close();
    await notifyTelegram('❌ Puppeteer broadcast: cookie hết hạn, cần login lại.');
    return;
  }

  const sentList = loadSent();
  let totalSent = 0;
  let totalFail = 0;

  for (const p of PAGES) {
    log(`\n📢 Page: ${p.name}`);

    // Get conversations via API
    log('📋 Lấy danh sách conversations...');
    const convs = await getConversations(p.id, 180);
    log(`📊 ${convs.length} conversations`);

    let count = 0;
    for (let i = startFrom; i < convs.length && count < maxPerPage; i++) {
      const conv = convs[i];
      const key = `${p.id}_${conv.psid}`;

      if (sentList.includes(key)) continue;

      count++;
      log(`[${count}/${Math.min(convs.length - startFrom, maxPerPage)}] → ${conv.name} (${conv.psid})...`);

      const result = await sendMessageInConversation(page, conv.psid, p.id);

      if (result.success) {
        totalSent++;
        log(`  ✅ OK`);
      } else {
        totalFail++;
        log(`  ❌ ${result.error}`);
      }

      sentList.push(key);
      saveSent(sentList);

      // Progress update every 10
      if (totalSent > 0 && totalSent % 10 === 0) {
        await notifyTelegram(`📢 Puppeteer broadcast: ${totalSent} gửi OK, ${totalFail} lỗi (${p.name})`);
      }

      // Delay 30-60s between messages (safe)
      await randomDelay(30, 60);
    }
  }

  await browser.close();

  const report = `📢 PUPPETEER BROADCAST HOÀN TẤT\n✅ Gửi: ${totalSent}\n❌ Lỗi: ${totalFail}`;
  log(report);
  await notifyTelegram(report);
}

main().catch(e => {
  log(`Fatal: ${e.message}`);
  notifyTelegram(`❌ Puppeteer broadcast lỗi: ${e.message.substring(0, 200)}`);
});
