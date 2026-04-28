/**
 * YU Mart — Broadcast inbox qua Puppeteer (Business Suite)
 * Gửi ảnh + tin nhắn random cho tất cả khách đã inbox page
 */

const puppeteer = require('puppeteer');
const fs = require('fs');
const path = require('path');

const COOKIES_FILE = '/home/claude/fb_cookies_vps.json';
const IMAGE_PATH = path.join(__dirname, 'yumart_dhc.jpg');
const LOG_FILE = '/home/claude/yumart_broadcast_puppeteer.log';
const SENT_FILE = '/home/claude/yumart_sent.json';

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
  const line = `[${new Date().toLocaleString('vi-VN', {timeZone:'Asia/Ho_Chi_Minh'})}] ${msg}`;
  console.log(line);
  fs.appendFileSync(LOG_FILE, line + '\n');
}

function randomDelay(min, max) {
  return new Promise(r => setTimeout(r, (Math.random() * (max - min) + min) * 1000));
}

function randomMessage() {
  return MESSAGES[Math.floor(Math.random() * MESSAGES.length)];
}

function loadSent() {
  try { return JSON.parse(fs.readFileSync(SENT_FILE, 'utf8')); } catch { return []; }
}

function saveSent(list) {
  fs.writeFileSync(SENT_FILE, JSON.stringify(list, null, 2));
}

async function notifyTelegram(msg) {
  try {
    await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: TELEGRAM_CHAT_ID, text: msg }),
    });
  } catch (e) {}
}

async function broadcastPage(browser, pageId, pageName, maxMessages = 500) {
  log(`\n${'='.repeat(50)}`);
  log(`📢 Page: ${pageName} (${pageId})`);

  const page = await browser.newPage();
  await page.setUserAgent('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36');
  await page.setViewport({ width: 1366, height: 768 });

  const cookies = JSON.parse(fs.readFileSync(COOKIES_FILE, 'utf8'));
  await page.setCookie(...cookies);

  // Open Business Suite inbox
  await page.goto(`https://business.facebook.com/latest/inbox/all?asset_id=${pageId}`, {
    waitUntil: 'networkidle2', timeout: 45000
  });
  await randomDelay(4, 6);

  const sentList = loadSent();
  let sentCount = 0;
  let failCount = 0;
  let skipCount = 0;

  // Process conversations by clicking each one in the sidebar
  for (let round = 0; round < maxMessages; round++) {
    try {
      // Wait for conversation list
      await page.waitForSelector('[role="row"], [role="listitem"]', { timeout: 10000 }).catch(() => null);

      // Get all conversation items in sidebar
      const convItems = await page.$$('div[role="row"]');
      if (!convItems.length) {
        log('No more conversations found');
        break;
      }

      // Find next unprocessed conversation
      let found = false;
      for (const item of convItems) {
        // Get name from conversation item
        const nameEl = await item.$('span');
        const name = nameEl ? await nameEl.evaluate(el => el.textContent) : '';

        if (!name || sentList.includes(`${pageId}_${name}`)) {
          continue; // Already sent or no name
        }

        found = true;

        // Click the conversation
        await item.click();
        await randomDelay(2, 3);

        // Find the message input
        const msgInput = await page.$('[role="textbox"][contenteditable="true"]');
        if (!msgInput) {
          log(`❌ No input found for "${name}"`);
          failCount++;
          sentList.push(`${pageId}_${name}`);
          saveSent(sentList);
          continue;
        }

        // Upload image first
        if (fs.existsSync(IMAGE_PATH)) {
          // Find file input (clip icon / attach button)
          const fileInputs = await page.$$('input[type="file"][accept*="image"]');
          if (fileInputs.length > 0) {
            await fileInputs[0].uploadFile(IMAGE_PATH);
            await randomDelay(3, 5);
            // Press enter to send image
            await page.keyboard.press('Enter');
            await randomDelay(2, 3);
          }
        }

        // Type and send text message
        const msg = randomMessage();
        await msgInput.click();
        await randomDelay(0.5, 1);

        // Type message character by character (natural typing)
        for (const char of msg) {
          if (char === '\n') {
            await page.keyboard.down('Shift');
            await page.keyboard.press('Enter');
            await page.keyboard.up('Shift');
          } else {
            await page.keyboard.type(char, { delay: 5 });
          }
        }
        await randomDelay(1, 2);

        // Send
        await page.keyboard.press('Enter');
        await randomDelay(2, 3);

        sentCount++;
        sentList.push(`${pageId}_${name}`);
        saveSent(sentList);
        log(`[${sentCount}] ✅ → ${name}`);

        // Progress update every 10 messages
        if (sentCount % 10 === 0) {
          await notifyTelegram(`📢 YU Mart broadcast: ${sentCount} tin đã gửi (${pageName})`);
        }

        // Random delay between conversations (30-60s for safety)
        await randomDelay(30, 60);
        break; // Go to next round
      }

      if (!found) {
        // Scroll down to load more conversations
        log('Scrolling to load more...');
        const sidebar = await page.$('[role="navigation"], [class*="inbox"]');
        if (sidebar) {
          await sidebar.evaluate(el => el.scrollBy(0, 500));
          await randomDelay(3, 5);
        } else {
          log('No more conversations to process');
          break;
        }
      }

    } catch (err) {
      failCount++;
      log(`❌ Error: ${err.message.substring(0, 150)}`);
      await randomDelay(5, 10);
    }
  }

  await page.close();
  return { sentCount, failCount, skipCount };
}

async function main() {
  const args = process.argv.slice(2);
  const maxPerPage = parseInt(args[0]) || 500;

  log('\n🚀 Starting YU Mart Puppeteer Broadcast...');
  log(`Max messages per page: ${maxPerPage}`);

  const browser = await puppeteer.launch({
    headless: 'new',
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
  });

  let totalSent = 0;
  let totalFail = 0;

  for (const p of PAGES) {
    const result = await broadcastPage(browser, p.id, p.name, maxPerPage);
    totalSent += result.sentCount;
    totalFail += result.failCount;
  }

  await browser.close();

  const report = `📢 BROADCAST YU MART HOÀN TẤT\n✅ Gửi: ${totalSent}\n❌ Lỗi: ${totalFail}`;
  log(report);
  await notifyTelegram(report);
}

main().catch(e => {
  log(`Fatal: ${e.message}`);
  notifyTelegram(`❌ Broadcast lỗi: ${e.message.substring(0, 200)}`);
});
