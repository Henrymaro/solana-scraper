import asyncio
import threading
import os
import time
from flask import Flask
from solana.rpc.async_api import AsyncClient
from solders.pubkey import Pubkey

# --- CONFIGURATION ---
# 1. PASTE YOUR HELIUS API KEY HERE
HELIUS_API_KEY = "ce1c8b5a-41c7-4c81-9f5f-445241f69091"

# 2. Kamino V2 Program ID
KAMINO_PROGRAM_ID = Pubkey.from_string("KLend2g3cP87fffoy8q1mQqGKjrxjC8boSyAYavgmjD")
# ---------------------

# --- FAKE WEB SERVER (Keeps Render Awake) ---
app = Flask(__name__)

@app.route('/')
def home():
    return "Bot is running..."

def run_web_server():
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)
# ----------------------------------------------

async def check_transaction(client, signature):
    try:
        tx = await client.get_transaction(signature, max_supported_transaction_version=0)
        if not tx.value: return

        meta = tx.value.transaction.meta
        if meta.err is not None: return 

        # --- UPGRADE: THE STRICT FILTER ---
        # We check the logs for specific Kamino Flash Loan instructions.
        # If we don't see "FlashBorrow" or "FlashRepay", we ignore it.
        logs = meta.log_messages
        is_flash_loan = False
        
        if logs:
            for log in logs:
                # We look for the specific instruction name
                if "FlashBorrow" in log or "flash_borrow" in log:
                    is_flash_loan = True
                    break
        
        if not is_flash_loan:
            return # EXIT: It was just a deposit/withdraw, not a trade.
        # ----------------------------------

        # Calculate Net Profit
        pre = meta.pre_balances[0]
        post = meta.post_balances[0]
        profit = post - pre
        
        if profit > 0:
            print(f"\n[$$$] FLASH LOAN SNIPED: {signature}")
            print(f"Profit: +{profit / 1_000_000_000:.6f} SOL")
            print(f"Link:   https://solscan.io/tx/{signature}\n")
            
    except Exception:
        pass

async def run_bot():
    if "PASTE_YOUR" in HELIUS_API_KEY:
        print("STOP! You forgot to paste your Helius Key.")
        return

    # Use HTTP Polling (Reliable on Cloud)
    rpc_url = f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY.strip()}"

    print(f"\n[Bot] Starting STRICT Flash Loan Scanner...")
    
    while True:
        try:
            async with AsyncClient(rpc_url, timeout=20) as client:
                print("[Bot] Connected! Filtering out noise (deposits/withdraws)...")
                
                last_signature = None
                scan_count = 0
                
                while True:
                    try:
                        # 1. Fetch latest transaction
                        response = await client.get_signatures_for_address(
                            KAMINO_PROGRAM_ID,
                            limit=1 
                        )
                        
                        if not response.value:
                            await asyncio.sleep(1)
                            continue

                        latest_info = response.value[0]
                        current_signature = latest_info.signature

                        # 2. Check if new
                        if current_signature != last_signature:
                            
                            if last_signature is not None:
                                await check_transaction(client, current_signature)

                            last_signature = current_signature
                            
                            # HEARTBEAT (Every ~15 mins)
                            scan_count += 1
                            if scan_count % 1000 == 0:
                                print(f"[Bot] Still alive. Scanned {scan_count} transactions...")

                        else:
                            await asyncio.sleep(1)

                    except asyncio.TimeoutError:
                        continue
                    except Exception as e:
                        print(f"[!] Warning: {repr(e)}")
                        break 
        
        except Exception as e:
            print(f"[!] Client Restarting: {e}")
            await asyncio.sleep(5)

def start_background_loop(loop):
    asyncio.set_event_loop(loop)
    loop.run_until_complete(run_bot())

if __name__ == "__main__":
    bot_loop = asyncio.new_event_loop()
    t = threading.Thread(target=start_background_loop, args=(bot_loop,))
    t.start()
    run_web_server()
