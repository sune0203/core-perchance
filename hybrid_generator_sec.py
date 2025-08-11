import time
import random
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
import undetected_chromedriver as uc
import requests
import os
from selenium.webdriver.support.ui import Select
import ftplib
from io import BytesIO
import re
from deep_translator import GoogleTranslator
import base64
from urllib.parse import unquote
import subprocess
import psutil
from openai import OpenAI


# CDN 설정 (CLOUDV FTP)
CDN_CONFIG = {
    "ftp_host": "115.68.92.164",                          # CLOUDV FTP 서버
    "ftp_port": 21,                                        # FTP 포트 (기본 21)
    "ftp_user": "coresolution1",                           # FTP 사용자명
    "ftp_pass": "nhw212821!",                              # FTP 비밀번호
    "ftp_upload_path": "/images/dipseek/",                 # FTP 업로드 경로 (dipseek으로 변경)
    "base_url": "https://coresolution1.smilecast.co.kr/images/dipseek/",  # CDN URL (dipseek으로 변경)
    "passive_mode": True                                   # 패시브 모드 사용
}

# Selenium 셀렉터 설정 (data-name 속성 기반 단순 CSS 셀렉터)
SELECTORS = {
    "style_dropdown": "select[data-name='artStyle']",   # 아트스타일
    "shape_dropdown": "select[data-name='shape']",      # shape
    "negative_input": "input[data-name='negative']",    # 부정프롬프트
    "description_input": "input[data-name='description']", # 긍정프롬프트
    "generate_button": "#generateButtonEl"              # 생성 버튼
}

# 좌표 설정 (textarea만 pyautogui 사용)
TEXTAREA_X = 907
TEXTAREA_Y = 218

# 스타일 드롭다운 좌표 (추정값 - 실제 화면에서 확인 필요)
STYLE_DROPDOWN_X = 995  # artStyle 드롭다운의 X 좌표
STYLE_DROPDOWN_Y = 308  # artStyle 드롭다운의 Y 좌표

# Shape 드롭다운 좌표 (portrait/square/landscape 선택용)
SHAPE_DROPDOWN_X = 1152  # shape 드롭다운의 X 좌표 (실제 값으로 수정 필요)
SHAPE_DROPDOWN_Y = 308  # shape 드롭다운의 Y 좌표 (실제 값으로 수정 필요)

# 부정 프롬프트 input 좌표
NEGATIVE_INPUT_X = 698  # 부정 프롬프트 input의 X 좌표 (실제 값으로 수정 필요)
NEGATIVE_INPUT_Y = 308  # 부정 프롬프트 input의 Y 좌표 (실제 값으로 수정 필요)

class HybridGenerator:
    def __init__(self):
        # OpenAI 설정
        try:
            self.openai_client = OpenAI(
                api_key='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'
            )
            print("✅ OpenAI 클라이언트 초기화 완료")
        except Exception as e:
            print(f"⚠️ OpenAI 클라이언트 초기화 오류: {e}")
            self.openai_client = None
        
        # 드라이버 초기화는 setup_driver에서만 수행
        self.driver = None
        self.wait = None
        # 새로운 사이트 URL로 변경
        self.url = "https://perchance.org/ai-character"
        self.image_dir = "generated_images"
        os.makedirs(self.image_dir, exist_ok=True)
        
    def translate_to_english(self, korean_text, custom_system_prompt=None):
        """한국어를 영어로 번역 (OpenAI GPT-4o 사용)"""
        try:
            # URL 디코딩 처리 추가
            try:
                decoded_text = unquote(korean_text)
                print(f"🔍 디코딩된 텍스트: {decoded_text}")
            except Exception as decode_error:
                print(f"⚠️ URL 디코딩 실패: {decode_error}")
                decoded_text = korean_text

            # OpenAI 클라이언트가 없으면 대체 번역 사용
            if not self.openai_client:
                print("⚠️ OpenAI 클라이언트가 없어 대체 번역 사용")
                return self.fallback_translate(decoded_text)

            print(f"🌐 OpenAI GPT-4o로 번역 시작: {decoded_text}")
            
            # 시스템 프롬프트 설정 (커스텀이 있으면 사용, 없으면 기본값)
            system_content = custom_system_prompt if custom_system_prompt else """다음 한글 설명을 AI 이미지 생성에 적합한 영어 프롬프트로 자연스럽게 변환해줘. 단순 직역하지 말고, 시각적으로 구체화된 영어 프롬프트로 출력해줘.
사용자가 단답식으로 입력 했더라도 그 이미지를 만들기 위한 영어 설명을 추가해서 구체화 시켜야함.

**다른 설명 없이 이미지생성을 위한 영어 프롬프트만 출력**"""
            
            # 최신 API 방식 사용
            response = self.openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {
                        "role": "system", 
                        "content": system_content
                    },
                    {
                        "role": "user", 
                        "content": f"사용자가 입력한 한글 설명: {decoded_text}"
                    }
                ],
                max_tokens=500,
                temperature=0.3
            )
            
            translated = response.choices[0].message.content.strip()
            print(f"✅ GPT-4o 번역 결과: {translated}")
            return translated
            
        except Exception as e:
            print(f"❌ OpenAI 번역 오류: {e}")
            print("🔄 대체 번역 사용...")
            return self.fallback_translate(decoded_text)
    
    def fallback_translate(self, korean_text):
        """대체 번역 메서드 (GoogleTranslator 사용)"""
        try:
            print(f"🔄 Google 번역기로 대체 번역: {korean_text}")
            translator = GoogleTranslator(source='ko', target='en')
            translated = translator.translate(korean_text)
            
            # 간단한 AI 이미지 생성용 키워드 추가
            enhanced_prompt = f"{translated}, detailed, high quality, photorealistic"
            print(f"✅ 대체 번역 결과: {enhanced_prompt}")
            return enhanced_prompt
            
        except Exception as e:
            print(f"❌ 대체 번역도 실패: {e}")
            return korean_text  # 모든 번역이 실패하면 원본 반환
        
    def setup_driver(self):
        """Selenium 드라이버 설정 (다중 인스턴스 충돌 방지)"""
        try:
            print("🔧 Chrome 드라이버 초기화 중...")
            
            # 고유 식별자 생성 (동시 실행 충돌 방지)
            import uuid
            import threading
            
            unique_id = str(uuid.uuid4())[:8]
            thread_id = threading.current_thread().ident
            process_pid = os.getpid()
            
            print(f"🆔 드라이버 인스턴스 ID: {unique_id} (Thread: {thread_id}, PID: {process_pid})")
            
            # Chrome 옵션 설정
            options = uc.ChromeOptions()
            
            # 기본 옵션들
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            options.add_argument('--disable-blink-features=AutomationControlled')
            options.add_argument('--start-maximized')  # 전체화면으로 시작
            
            # 다중 인스턴스 충돌 방지를 위한 설정
            temp_user_data = os.path.join(os.getcwd(), "temp_chrome_data", f"chrome_{unique_id}")
            os.makedirs(temp_user_data, exist_ok=True)
            options.add_argument(f'--user-data-dir={temp_user_data}')
            print(f"📁 고유 사용자 데이터 디렉토리: {temp_user_data}")
            
            # 고유한 원격 디버깅 포트
            debug_port = 9222 + random.randint(100, 999)
            options.add_argument(f'--remote-debugging-port={debug_port}')
            print(f"🔌 디버깅 포트: {debug_port}")
            
            # 인스턴스 정보 저장 (정리용)
            self.instance_info = {
                "unique_id": unique_id,
                "thread_id": thread_id,
                "process_pid": process_pid,
                "debug_port": debug_port,
                "user_data_dir": temp_user_data
            }
            
            # 드라이버 초기화
            try:
                print(f"🚀 Chrome 드라이버 시작 중... (ID: {unique_id})")
                self.driver = uc.Chrome(options=options, version_main=138)
                print(f"✅ 드라이버 초기화 성공 (ID: {unique_id})")
            except Exception as e:
                print(f"⚠️ version_main=138 실패: {e}")
                self.driver = uc.Chrome(options=options)
                print(f"✅ 드라이버 초기화 성공 (자동 감지, ID: {unique_id})")
            
            # 전체화면 설정
            self.driver.maximize_window()
            self.wait = WebDriverWait(self.driver, 20)
            time.sleep(2)
            
            # 드라이버 세션 정보 추가
            if hasattr(self.driver, 'session_id'):
                self.instance_info["session_id"] = self.driver.session_id
                print(f"🔗 세션 ID: {self.driver.session_id}")
            
            # ChromeDriver 프로세스 PID 저장
            if hasattr(self.driver, 'service') and hasattr(self.driver.service, 'process'):
                self.instance_info["chromedriver_pid"] = self.driver.service.process.pid
                print(f"🔍 ChromeDriver PID: {self.driver.service.process.pid}")
            
            print(f"✅ Chrome 드라이버 초기화 완료 (인스턴스: {unique_id})")
            return True
            
        except Exception as e:
            print(f"❌ 드라이버 초기화 실패: {e}")
            # 실패 시 임시 디렉토리 정리
            if hasattr(self, 'instance_info') and 'user_data_dir' in self.instance_info:
                try:
                    import shutil
                    if os.path.exists(self.instance_info['user_data_dir']):
                        shutil.rmtree(self.instance_info['user_data_dir'], ignore_errors=True)
                        print(f"🧹 실패한 인스턴스 임시 디렉토리 정리 완료")
                except:
                    pass
            return False
    
    def navigate_to_perchance(self, check_cancelled=None):
        """Perchance 페이지로 이동"""
        try:
            print(f"🌐 Perchance 사이트 접속 중: {self.url}")
            self.driver.get(self.url)
            
            # 취소 확인 (페이지 로딩 중)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 페이지 로딩 중")
                return False
            
            # 페이지 로딩 대기
            time.sleep(10)  # 충분한 로딩 시간
            
            # 취소 확인 (페이지 로딩 후)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 페이지 로딩 후")
                return False
            
            # 쿠키/개인정보 동의 모달 처리 (이 사이트에서는 모달이 없음)
            # modal_success = self.handle_privacy_modal(check_cancelled)
            # 
            # if not modal_success:
            #     print("❌ 개인정보 동의 모달 처리 실패로 인한 페이지 로딩 실패")
            #     return False
            
            print("✅ 페이지 로딩 완료!")
            return True
            
        except Exception as e:
            print(f"❌ 페이지 로딩 실패: {e}")
            return False
    
    def handle_privacy_modal(self, check_cancelled=None):
        """쿠키/개인정보 처리 동의 모달 처리 (15초 최대 대기)"""
        try:
            print("🍪 개인정보 동의 모달 확인 시작...")
            
            # 다양한 모달 버튼 셀렉터들
            modal_selectors = [
                # SAVE & EXIT 버튼들
                "button#save-and-exit",
                "button[id='save-and-exit']", 
                ".css-47sehv",
                "button.css-47sehv",
                
                # DISAGREE/CLOSE 버튼들  
                "button.qc-cmp2-close-icon",
                "button[aria-label='DISAGREE']",
                "#qc-cmp2-ui > div.qc-cmp2-consent-info > div > div.qc-cmp2-close > button",
                
                # REJECT ALL 버튼
                "button#reject-all-btn",
                "button[id='reject-all-btn']",
                ".css-8rroe4",
                
                # ACCEPT ALL 버튼 (마지막 수단)
                "button#accept-all-btn",
                "button[id='accept-all-btn']"
            ]
            
            modal_found = False
            modal_closed = False
            
            # 15초간 매초 확인
            for wait_second in range(1, 16):
                print(f"⏳ 쿠키 모달 대기 중... ({wait_second}/15초)")
                
                # 취소 확인 (쿠키 모달 대기 중)
                if check_cancelled and check_cancelled():
                    print("🚫 작업 취소됨 - 쿠키 모달 처리 중")
                    return False
                
                time.sleep(1)
                
                # 매초마다 모달 확인
                for i, selector in enumerate(modal_selectors):
                    try:
                        # XPath 셀렉터 처리
                        if selector.startswith("//"):
                            button = self.driver.find_element(By.XPATH, selector)
                        else:
                            button = self.driver.find_element(By.CSS_SELECTOR, selector)
                        
                        if button and button.is_displayed():
                            print(f"✅ 쿠키 모달 발견! ({wait_second}초 후 감지)")
                            print(f"🔍 사용된 셀렉터 [{i+1}]: {selector}")
                            modal_found = True
                            
                            # 버튼 클릭 시도
                            click_success = False
                            
                            # 1차: 일반 클릭
                            try:
                                button.click()
                                print("🖱️ 일반 클릭 성공")
                                click_success = True
                            except Exception as e:
                                print(f"⚠️ 일반 클릭 실패: {e}")
                            
                            # 2차: JavaScript 클릭
                            if not click_success:
                                try:
                                    self.driver.execute_script("arguments[0].click();", button)
                                    print("🖱️ JavaScript 클릭 성공")
                                    click_success = True
                                except Exception as e:
                                    print(f"⚠️ JavaScript 클릭 실패: {e}")
                            
                            # 3차: Actions 클릭
                            if not click_success:
                                try:
                                    ActionChains(self.driver).move_to_element(button).click().perform()
                                    print("🖱️ Actions 클릭 성공")
                                    click_success = True
                                except Exception as e:
                                    print(f"⚠️ Actions 클릭 실패: {e}")
                            
                            if click_success:
                                print("⏳ 모달 닫힘 확인 중... (3초 대기)")
                                time.sleep(3)  # 모달 닫힘 대기
                                
                                # 모달이 실제로 닫혔는지 확인
                                modal_still_exists = self.check_modal_exists()
                                
                                if not modal_still_exists:
                                    print("✅ 개인정보 동의 모달 성공적으로 닫힘!")
                                    modal_closed = True
                                    return True
                                else:
                                    print("⚠️ 모달이 여전히 존재함. 다른 버튼 시도...")
                                    continue
                    
                    except Exception as e:
                        # 이 셀렉터로는 찾지 못함, 다음 시도
                        continue
                
                # 모달을 성공적으로 닫았으면 루프 종료
                if modal_closed:
                    break
                    
                # 모달을 찾았지만 닫지 못했으면 계속 시도
                if modal_found and not modal_closed:
                    print(f"🔄 모달 발견했지만 닫지 못함. 계속 시도... ({wait_second}초)")
            
            # XPath로 텍스트 기반 검색도 시도
            if not modal_closed:
                print("🔍 XPath 텍스트 검색 시도...")
                xpath_selectors = [
                    "//button[contains(text(), 'SAVE') and contains(text(), 'EXIT')]",
                    "//button[contains(text(), 'DISAGREE')]",
                    "//button[contains(text(), 'REJECT')]",
                    "//button[contains(text(), 'ACCEPT')]"
                ]
                
                for xpath in xpath_selectors:
                    try:
                        button = self.driver.find_element(By.XPATH, xpath)
                        if button and button.is_displayed():
                            print(f"✅ XPath로 모달 버튼 발견: {xpath}")
                            
                            # 클릭 시도
                            try:
                                button.click()
                                print("🖱️ XPath 버튼 클릭 성공")
                                time.sleep(3)
                                
                                if not self.check_modal_exists():
                                    print("✅ XPath 버튼으로 모달 닫힘 성공!")
                                    modal_closed = True
                                    return True
                                    
                            except Exception as e:
                                print(f"⚠️ XPath 버튼 클릭 실패: {e}")
                                continue
                                
                    except Exception as e:
                        continue
            
            # 최종 결과 처리
            if modal_closed:
                return True
            elif modal_found:
                print("❌ 모달을 발견했지만 15초 동안 닫지 못했습니다!")
                print("🚫 모달 처리 실패로 인한 작업 중단")
                return False
            else:
                print("ℹ️ 15초간 대기했지만 개인정보 동의 모달이 나타나지 않음")
                print("   (이미 처리되었거나 모달이 없는 것으로 추정)")
                return True  # 모달이 없으면 성공으로 처리
            
        except Exception as e:
            print(f"❌ 모달 처리 중 치명적 오류: {e}")
            return False
    
    def check_modal_exists(self):
        """모달이 아직 존재하는지 확인"""
        try:
            # 모달 컨테이너 확인
            modal_containers = [
                "#qc-cmp2-ui",
                ".qc-cmp2-consent-info", 
                "div[role='dialog'][aria-label='Privacy']",
                ".css-et7rti"
            ]
            
            for container in modal_containers:
                try:
                    modal = self.driver.find_element(By.CSS_SELECTOR, container)
                    if modal and modal.is_displayed():
                        return True  # 모달이 여전히 존재
                except:
                    continue
            
            return False  # 모달이 닫힘
                    
        except Exception as e:
            print(f"⚠️ 모달 존재 확인 오류: {e}")
            return True  # 확실하지 않으면 존재한다고 가정
    
    def cleanup_driver(self):
        """현재 드라이버 인스턴스만 안전하게 정리 (다른 인스턴스에 영향 없음)"""
        try:
            instance_id = getattr(self, 'instance_info', {}).get('unique_id', 'unknown')
            print(f"🧹 드라이버 정리 시작... (인스턴스: {instance_id})")
            
            # 현재 인스턴스 정보 수집
            driver_session_id = None
            chrome_process_pid = None
            chromedriver_process_pid = None
            user_data_dir = None
            
            # 저장된 인스턴스 정보 활용
            if hasattr(self, 'instance_info'):
                chromedriver_process_pid = self.instance_info.get('chromedriver_pid')
                user_data_dir = self.instance_info.get('user_data_dir')
                driver_session_id = self.instance_info.get('session_id')
                
                print(f"📋 인스턴스 정보:")
                print(f"   - ID: {self.instance_info.get('unique_id', 'N/A')}")
                print(f"   - 세션 ID: {driver_session_id}")
                print(f"   - ChromeDriver PID: {chromedriver_process_pid}")
                print(f"   - 사용자 데이터 디렉토리: {user_data_dir}")
            
            # 현재 드라이버에서 추가 정보 수집
            if hasattr(self, 'driver') and self.driver:
                try:
                    if not driver_session_id:
                        driver_session_id = self.driver.session_id
                        print(f"🔍 드라이버 세션 ID: {driver_session_id}")
                    
                    # ChromeDriver 프로세스 PID
                    if not chromedriver_process_pid and hasattr(self.driver, 'service') and hasattr(self.driver.service, 'process'):
                        chromedriver_process_pid = self.driver.service.process.pid
                        print(f"🔍 ChromeDriver 프로세스 PID: {chromedriver_process_pid}")
                    
                    # Chrome 브라우저 프로세스 PID 찾기
                    if chromedriver_process_pid:
                        try:
                            for proc in psutil.process_iter(['pid', 'name', 'ppid']):
                                try:
                                    if (proc.info['name'] and 
                                        'chrome.exe' in proc.info['name'].lower() and
                                        proc.info['ppid'] == chromedriver_process_pid):
                                        chrome_process_pid = proc.info['pid']
                                        print(f"🔍 Chrome 브라우저 PID: {chrome_process_pid}")
                                        break
                                except:
                                    continue
                        except:
                            pass
                        
                except Exception:
                    pass  # 정보 수집 실패는 무시
            
            # 1. Selenium 드라이버 정상 종료 시도
            if hasattr(self, 'driver') and self.driver:
                try:
                    print(f"🚪 Selenium 드라이버 종료 중... (인스턴스: {instance_id})")
                    self.driver.quit()
                    print(f"✅ Selenium 드라이버 정상 종료 완료 (인스턴스: {instance_id})")
                except Exception as quit_error:
                    print(f"⚠️ 드라이버 quit() 실패: {quit_error}")
                finally:
                    self.driver = None
            
            # 2. 현재 인스턴스의 ChromeDriver 프로세스만 정리
            if chromedriver_process_pid:
                try:
                    print(f"🎯 ChromeDriver 프로세스 정리 (PID: {chromedriver_process_pid}, 인스턴스: {instance_id})...")
                    proc = psutil.Process(chromedriver_process_pid)
                    if proc.is_running():
                        # 프로세스가 현재 인스턴스 것인지 확인
                        proc_info = proc.as_dict(['pid', 'name', 'cmdline'])
                        if 'chromedriver' in str(proc_info.get('name', '')).lower():
                            proc.terminate()
                            proc.wait(timeout=3)
                            print(f"✅ ChromeDriver 프로세스 {chromedriver_process_pid} 정리 완료")
                        else:
                            print(f"⚠️ PID {chromedriver_process_pid}는 ChromeDriver가 아님")
                except psutil.TimeoutExpired:
                    try:
                        proc.kill()
                        print(f"🔨 ChromeDriver 프로세스 {chromedriver_process_pid} 강제 종료")
                    except Exception:
                        pass
                except psutil.NoSuchProcess:
                    print(f"ℹ️ ChromeDriver 프로세스 {chromedriver_process_pid}는 이미 종료됨")
                except Exception as cd_error:
                    print(f"⚠️ ChromeDriver 프로세스 {chromedriver_process_pid} 정리 실패: {cd_error}")
            
            # 3. 현재 인스턴스의 Chrome 브라우저 프로세스만 정리 
            if chrome_process_pid and chrome_process_pid != chromedriver_process_pid:
                try:
                    print(f"🎯 Chrome 브라우저 프로세스 정리 (PID: {chrome_process_pid}, 인스턴스: {instance_id})...")
                    proc = psutil.Process(chrome_process_pid)
                    if proc.is_running():
                        # 프로세스가 Chrome인지 확인
                        proc_info = proc.as_dict(['pid', 'name', 'cmdline'])
                        if 'chrome' in str(proc_info.get('name', '')).lower():
                            proc.terminate()
                            proc.wait(timeout=3)
                            print(f"✅ Chrome 브라우저 프로세스 {chrome_process_pid} 정리 완료")
                        else:
                            print(f"⚠️ PID {chrome_process_pid}는 Chrome이 아님")
                except psutil.TimeoutExpired:
                    try:
                        proc.kill()
                        print(f"🔨 Chrome 브라우저 프로세스 {chrome_process_pid} 강제 종료")
                    except Exception:
                        pass
                except psutil.NoSuchProcess:
                    print(f"ℹ️ Chrome 브라우저 프로세스 {chrome_process_pid}는 이미 종료됨")
                except Exception as chrome_error:
                    print(f"⚠️ Chrome 브라우저 프로세스 {chrome_process_pid} 정리 실패: {chrome_error}")
            
            # 4. 임시 사용자 데이터 디렉토리 정리
            if user_data_dir and os.path.exists(user_data_dir):
                try:
                    print(f"📁 임시 사용자 데이터 디렉토리 정리 중... (인스턴스: {instance_id})")
                    time.sleep(1)  # 프로세스 완전 종료 대기
                    
                    import shutil
                    shutil.rmtree(user_data_dir, ignore_errors=True)
                    
                    if not os.path.exists(user_data_dir):
                        print(f"✅ 임시 디렉토리 정리 완료: {user_data_dir}")
                    else:
                        print(f"⚠️ 임시 디렉토리가 완전히 삭제되지 않음: {user_data_dir}")
                        
                except Exception as dir_error:
                    print(f"⚠️ 임시 디렉토리 정리 실패: {dir_error}")
            
            # 5. 인스턴스 정보 정리
            if hasattr(self, 'instance_info'):
                delattr(self, 'instance_info')
                print(f"🧹 인스턴스 정보 정리 완료 (인스턴스: {instance_id})")
            
            print(f"✅ 드라이버 정리 완료! (인스턴스: {instance_id}, 다른 인스턴스는 영향 없음)")
                        
        except Exception as e:
            print(f"⚠️ 드라이버 정리 중 오류: {e}")
        
        # 메모리 정리
        try:
            import gc
            gc.collect()
            print("🧹 메모리 가비지 컬렉션 완료")
        except:
            pass
    
    def input_text_and_enter(self, description, shape="Portrait", negative_prompt="nsfw, sexual organs, genitals", art_style="no_style"):
        """새로운 사이트 구조에 맞게 텍스트 입력 및 설정 (XPath 기반)"""
        try:
            print("⏳ 페이지 요소 로딩 대기 중...")
            time.sleep(5)  # 페이지 로딩 대기
            
            # 입력을 위해 #outputIframeEl iframe으로 전환
            print("🔄 입력을 위해 #outputIframeEl iframe으로 전환 중...")
            output_iframe = WebDriverWait(self.driver, 20).until(
                EC.presence_of_element_located((By.ID, "outputIframeEl"))
            )
            self.driver.switch_to.frame(output_iframe)
            print("✅ 입력용 iframe 전환 완료")
            
            # 1. Shape 선택 (드롭다운) - XPath 사용
            print("🔍 Shape 드롭다운 찾는 중...")
            shape_dropdown = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SELECTORS["shape_dropdown"]))
            )
            shape_select = Select(shape_dropdown)
            
            # Shape 옵션 매핑 (새로운 사이트 value에 맞게 수정)
            shape_mapping = {
                "portrait": "512x768",
                "square": "512x512", 
                "landscape": "768x512"
            }
            
            selected_shape_value = shape_mapping.get(shape.lower(), "512x768")  # 기본값은 Portrait
            print(f"🎯 선택할 Shape 값: {selected_shape_value}")
            
            shape_select.select_by_value(selected_shape_value)
            print(f"✅ Shape '{selected_shape_value}' 선택 완료")
            time.sleep(1)
            
            # 2. 스타일 선택 (드롭다운) - XPath 사용
            print("🔍 스타일 드롭다운 찾는 중...")
            style_dropdown = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SELECTORS["style_dropdown"]))
            )
            style_select = Select(style_dropdown)
            
            # 스타일 매핑 (새로운 사이트의 실제 value에 맞게 수정)
            style_mapping = {
                "concept art": "concept art, digital art, illustration, league of legends style concept art, inspired by wlop style, 8k, fine details, sharp, very detailed, high resolution",
                "digital painting": "award-winning digital art, trending on artstation, by atey ghailan, by greg rutkowski, by greg tocchini, by james gilleard, 8k, high resolution, best quality",
                "oil painting": "photorealistic oil painting, by charlie bowater, by wlop, trending on artstation",
                "fantasy painting": "d&d, fantasy, highly detailed, digital painting, artstation, sharp focus, fantasy art, illustration, 8k, in the style of greg rutkowski",
                "fantasy portrait": "d&d, fantasy, highly detailed, digital painting, artstation, sharp focus, fantasy art, character art, illustration, 8k, art by artgerm and greg rutkowski",
                "studio ghibli": "studio ghibli style art, sharp, very detailed, high resolution, inspired by hayao miyazaki, anime, screenshot from ghibli movie",
                "anime": "anime masterpiece, intricate, highly detailed, pixiv, anime screenshot, 4k, screenshot from your name anime, garden of words screencap, high quality",
                "photorealistic": "sharp focus, professional photography, masterpiece, ultra detailed photograph, high quality, 8k, raw",
                "cute figurine": "figurine, modern Disney style, octane render, chibi",
                "pencil": "award winning pencil illustration, highly detailed, 4k",
                "illustration": "beautiful shadowing, 3d shadowing, reflective surfaces, 8k, beautifully detailed pencil illustration, intricate, epic composition, masterpiece, bold complimentary colors, masterfully illustrated by artgerm, range murata, alphonse mucha",
                "crayon drawing": "crayon drawing",
                "watercolor": "watercolor, high resolution, intricate, elegant, 4k, wallpaper, concept art",
                "no_style": ""  # 빈 값이 𝗡𝗼 𝘀𝘁𝘆𝗹𝗲
            }
            
            selected_style_value = style_mapping.get(art_style.lower(), "")  # no_style 기본값
            print(f"🎯 선택할 Art Style 값: {selected_style_value}")
            
            style_select.select_by_value(selected_style_value)
            print(f"✅ Art Style '{art_style}' 선택 완료")
            time.sleep(1)
            
            # 3. 부정 프롬프트 입력 (XPath 사용)
            print("🔍 부정 프롬프트 입력창 찾는 중...")
            negative_input = WebDriverWait(self.driver, 10).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, SELECTORS["negative_input"]))
            )
            time.sleep(1)  # 추가 대기
            negative_input.click()  # 클릭하여 포커스
            negative_input.clear()
            negative_input.send_keys(negative_prompt)
            print("✅ 부정 프롬프트 입력 완료")
            time.sleep(1)
            
            # 4. 메인 프롬프트 번역 (한글 → 영어)
            translated_description = self.translate_to_english(description)
            print(f"✅ 프롬프트 번역 완료: {translated_description}")

            # 5. 메인 프롬프트 입력 (XPath 사용)
            print("🔍 메인 프롬프트 입력창 찾는 중...")
            description_input = WebDriverWait(self.driver, 10).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, SELECTORS["description_input"]))
            )
            time.sleep(1)  # 추가 대기
            description_input.click()  # 클릭하여 포커스
            description_input.clear()
            description_input.send_keys(translated_description)
            print("✅ 메인 프롬프트 입력 완료")
            time.sleep(1)

            # 6. 엔터 키 입력 또는 생성 버튼 클릭
            print("🎯 이미지 생성 실행...")
            try:
                # 우선 엔터 키 시도
                description_input.send_keys(Keys.RETURN)
                print("✅ 엔터 키 입력 완료")
            except Exception as e:
                print(f"⚠️ 엔터 키 실패, 생성 버튼 클릭 시도: {e}")
                try:
                    # 생성 버튼 클릭 시도
                    generate_button = self.driver.find_element(By.CSS_SELECTOR, SELECTORS["generate_button"])
                    generate_button.click()
                    print("✅ 생성 버튼 클릭 완료")
                except Exception as btn_error:
                    print(f"⚠️ 생성 버튼 클릭도 실패: {btn_error}")

            print("⏳ 이미지 생성 중... 대기합니다.")
            time.sleep(20)  # 이미지 생성 대기
            
            # 입력 완료 후 기본 프레임으로 복귀 (이미지 검색을 위해)
            self.driver.switch_to.default_content()
            print("🔙 입력 완료 후 기본 프레임으로 복귀")
            
            return True
                
        except Exception as e:
            print(f"❌ 텍스트 입력 실패: {e}")
            # 에러 시에도 기본 프레임으로 복귀
            try:
                self.driver.switch_to.default_content()
            except:
                pass
            return False
    
    def upload_to_cdn(self, image_data, filename):
        """base64 이미지 데이터를 CLOUDV FTP에 업로드"""
        try:
            print(f"📡 FTP 업로드 시작: {filename}")
            
            # FTP 연결 정보 확인
            if not CDN_CONFIG["ftp_user"] or not CDN_CONFIG["ftp_pass"]:
                print("⚠️ FTP 인증 정보가 설정되지 않음. 로컬 저장으로 대체...")
                return self.save_local_image(image_data, filename)
            
            # base64 데이터 파싱
            if image_data.startswith('data:image/'):
                header, encoded = image_data.split(',', 1)
                
                # 이미지 형식 확인
                if 'jpeg' in header or 'jpg' in header:
                    content_type = 'image/jpeg'
                    file_ext = 'jpg'
                elif 'png' in header:
                    content_type = 'image/png'
                    file_ext = 'png'
                elif 'webp' in header:
                    content_type = 'image/webp'
                    file_ext = 'webp'
                else:
                    content_type = 'image/jpeg'
                    file_ext = 'jpg'
                
                # base64 디코딩
                image_binary = base64.b64decode(encoded)
                
                # FTP 연결 및 업로드
                ftp = None
                try:
                    print(f"🔗 FTP 서버에 연결 중: {CDN_CONFIG['ftp_host']}")
                    
                    # FTP 연결
                    ftp = ftplib.FTP()
                    ftp.connect(CDN_CONFIG["ftp_host"], CDN_CONFIG["ftp_port"])
                    ftp.login(CDN_CONFIG["ftp_user"], CDN_CONFIG["ftp_pass"])
                    
                    # 패시브 모드 설정
                    if CDN_CONFIG["passive_mode"]:
                        ftp.set_pasv(True)
                    
                    print("✅ FTP 연결 성공")
                    
                    # 업로드 디렉토리로 이동 (없으면 생성 시도)
                    upload_path = CDN_CONFIG["ftp_upload_path"].strip('/')
                    if upload_path:
                        try:
                            ftp.cwd('/')  # 루트로 이동
                            for folder in upload_path.split('/'):
                                if folder:
                                    try:
                                        ftp.cwd(folder)
                                    except ftplib.error_perm:
                                        # 폴더가 없으면 생성
                                        print(f"📁 폴더 생성: {folder}")
                                        ftp.mkd(folder)
                                        ftp.cwd(folder)
                        except Exception as path_error:
                            print(f"⚠️ 경로 설정 실패: {path_error}")
                            print("루트 디렉토리에 업로드합니다.")
                    
                    # 파일명 설정
                    remote_filename = f"{filename}.{file_ext}"
                    
                    # 바이너리 모드로 파일 업로드
                    bio = BytesIO(image_binary)
                    print(f"📤 파일 업로드 중: {remote_filename}")
                    
                    ftp.storbinary(f'STOR {remote_filename}', bio)
                    
                    # 업로드 성공
                    cdn_url = f"{CDN_CONFIG['base_url']}{remote_filename}"
                    print(f"✅ FTP 업로드 성공: {cdn_url}")
                    
                    return {
                        "success": True,
                        "url": cdn_url,
                        "filename": remote_filename,
                        "size": len(image_binary),
                        "method": "FTP"
                    }
                    
                except ftplib.all_errors as ftp_error:
                    print(f"❌ FTP 오류: {ftp_error}")
                    return self.save_local_image(image_data, filename)
                    
                except Exception as upload_error:
                    print(f"❌ 업로드 오류: {upload_error}")
                    return self.save_local_image(image_data, filename)
                    
                finally:
                    # FTP 연결 종료
                    if ftp:
                        try:
                            ftp.quit()
                            print("🔐 FTP 연결 종료")
                        except:
                            try:
                                ftp.close()
                            except:
                                pass
            
            else:
                print("❌ 올바르지 않은 이미지 데이터 형식")
                return self.save_local_image(image_data, filename)
            
        except Exception as e:
            print(f"❌ FTP 업로드 오류: {e}")
            # 오류 시 로컬 저장으로 대체
            return self.save_local_image(image_data, filename)
    
    def save_local_image(self, image_data, filename):
        """로컬 저장 (CDN 업로드 실패 시 대체용)"""
        try:
            print(f"💾 로컬 임시 저장: {filename}")
            
            if image_data.startswith('data:image/'):
                header, encoded = image_data.split(',', 1)
                
                # 이미지 형식 확인
                if 'jpeg' in header or 'jpg' in header:
                    file_ext = 'jpg'
                elif 'png' in header:
                    file_ext = 'png'
                elif 'webp' in header:
                    file_ext = 'webp'
                else:
                    file_ext = 'jpg'
                
                # base64 디코딩
                image_binary = base64.b64decode(encoded)
                
                # 임시 로컬 저장 (VM 로컬)
                temp_dir = os.path.join(os.getcwd(), "temp_images")
                os.makedirs(temp_dir, exist_ok=True)
                
                full_filename = f"{filename}.{file_ext}"
                filepath = os.path.join(temp_dir, full_filename)
                
                with open(filepath, 'wb') as f:
                    f.write(image_binary)
                
                print(f"✅ 로컬 임시 저장 완료: {full_filename}")
                print(f"⚠️ 주의: FTP 업로드 실패로 인한 임시 파일입니다.")
                
                return {
                    "success": True,
                    "url": f"file://{filepath}",  # 로컬 파일 경로 (임시)
                    "filename": full_filename,
                    "size": len(image_binary),
                    "method": "LOCAL_TEMP",  # 임시 파일 표시
                    "temp_file": filepath  # 삭제용 경로
                }
                    
        except Exception as e:
            print(f"❌ 로컬 저장 실패: {e}")
            return {
                "success": False,
                "error": str(e)
            }
    
    def download_count_images(self, count, check_cancelled=None):
        """count 개수만큼 이미지를 다운로드하고 업로드 (새로운 사이트 구조에 맞게 수정)"""
        image_data_list = []
        
        try:
            print(f"⏳ 이미지 생성 완료 대기 중...")
            time.sleep(15)  # 이미지 생성 대기
            
            # 취소 확인
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 이미지 생성 대기 후")
                return False
            
            # iframe 기반 이미지 검색 (#outputAreaEl > iframe.text-to-image-plugin-image-iframe)
            try:
                print("🔍 iframe들에서 이미지 검색 중...")
                
                max_wait_time = 300  # 5분 최대 대기
                wait_interval = 5    # 5초 간격 (빠른 수집을 위해)
                current_wait = 0
                min_required = max(1, int(count * 0.8))  # 최소 80% 이상 필요
                
                print(f"📋 대기 설정: 최대 {max_wait_time}초, 최소 필요 이미지: {min_required}개 (요청: {count}개)")
                
                while len(image_data_list) < count and current_wait < max_wait_time:
                    # 취소 확인 (이미지 생성 대기 중)
                    if check_cancelled and check_cancelled():
                        print("🚫 작업 취소됨 - 이미지 생성 대기 중")
                        return False
                    
                    # outputAreaEl에서 iframe들 찾기
                    try:
                        # #outputIframeEl로 전환 (outputAreaEl이 이 iframe 안에 있음)
                        print("🔄 #outputIframeEl iframe으로 전환하여 outputAreaEl 찾기...")
                        try:
                            self.driver.switch_to.default_content()  # 먼저 기본 프레임으로
                            output_iframe = WebDriverWait(self.driver, 10).until(
                                EC.presence_of_element_located((By.ID, "outputIframeEl"))
                            )
                            self.driver.switch_to.frame(output_iframe)
                            print("✅ #outputIframeEl로 전환 성공")
                        except Exception as iframe_error:
                            print(f"❌ #outputIframeEl 전환 실패: {iframe_error}")
                            continue
                        
                        # Anti-bot 보호 우회 시도
                        print("🔧 Anti-bot 보호 우회 시도 중...")
                        try:
                            # 1. 개발자 도구 시뮬레이션 (F12 키 누르기)
                            self.driver.execute_script("console.log('Dev tools simulation');")
                            
                            # 2. 마우스 이벤트 시뮬레이션 (페이지 클릭)
                            self.driver.execute_script("document.body.click();")
                            
                            # 3. 스크롤 이벤트 (사용자 활동 시뮬레이션)
                            self.driver.execute_script("window.scrollTo(0, 100); window.scrollTo(0, 0);")
                            
                            # 4. 페이지 포커스
                            self.driver.execute_script("window.focus();")
                            
                            time.sleep(2)  # 보호 해제 대기
                            print("✅ Anti-bot 우회 시도 완료")
                        except Exception as bypass_error:
                            print(f"⚠️ Anti-bot 우회 시도 실패: {bypass_error}")
                        
                        # outputAreaEl 찾기 (여러 방법으로 시도)
                        print("🔍 #outputAreaEl 찾는 중...")
                        output_area = None
                        
                        # 방법 1: outputIframeEl 내부에서 outputAreaEl 직접 찾기
                        try:
                            print("  🔍 방법1: outputIframeEl 내부에서 outputAreaEl 찾기...")
                            output_area = WebDriverWait(self.driver, 10).until(
                                EC.presence_of_element_located((By.ID, "outputAreaEl"))
                            )
                            print("  ✅ 방법1 성공: outputIframeEl 내부에서 outputAreaEl 발견!")
                        except Exception as direct_error:
                            print(f"  ❌ 방법1 실패: {direct_error}")
                        
                        if not output_area:
                            print("❌ outputIframeEl 내부에서 outputAreaEl을 찾을 수 없음")
                            continue
                            
                        # iframe.text-to-image-plugin-image-iframe 클래스를 가진 iframe들 찾기
                        image_iframes = output_area.find_elements(By.CSS_SELECTOR, "iframe.text-to-image-plugin-image-iframe")
                        print(f"📊 현재 발견된 이미지 iframe: {len(image_iframes)}개")
                        
                        # 각 iframe의 클래스명도 출력
                        for idx, iframe in enumerate(image_iframes):
                            iframe_class = iframe.get_attribute('class')
                            iframe_id = iframe.get_attribute('id') 
                            print(f"  iframe[{idx}] class='{iframe_class}' id='{iframe_id}'")
                        
                        # 각 iframe에서 빠르게 이미지 수집 (요청받은 개수만큼만)
                        collected_this_round = 0
                        for i, iframe in enumerate(image_iframes):
                            if len(image_data_list) >= count:
                                break  # 요청한 개수만큼 찾았으면 중단
                            
                            try:
                                print(f"🔍 이미지 iframe {i+1}/{len(image_iframes)} 처리 중...")
                                
                                # iframe으로 전환 전에 현재 프레임 확인
                                print(f"  📍 현재 프레임에서 iframe으로 전환 시도...")
                                self.driver.switch_to.frame(iframe)
                                print(f"  ✅ iframe {i+1} 전환 완료")
                                
                                # iframe 로딩 대기 (더 길게)
                                time.sleep(2)
                                
                                # resultImgEl 찾기 (다양한 방법으로 시도)
                                result_img = None
                                img_src = None
                                
                                # iframe 내부 문서 로딩 대기
                                print(f"  🌐 iframe {i+1} 내부 문서 로딩 대기 중...")
                                try:
                                    # iframe 내부 문서가 로드될 때까지 대기
                                    WebDriverWait(self.driver, 20).until(
                                        lambda driver: driver.execute_script("return document.readyState") == "complete"
                                    )
                                    print(f"  ✅ iframe {i+1} 내부 문서 로딩 완료")
                                except Exception as loading_error:
                                    print(f"  ⚠️ iframe {i+1} 로딩 대기 실패: {loading_error}")
                                
                                # resultImgEl이 존재하고 src가 base64로 시작할 때까지 기다리기
                                print(f"  ⏳ iframe {i+1}에서 resultImgEl의 base64 이미지 로딩 대기...")
                                result_img_found = False
                                for wait_attempt in range(30):  # 최대 30번 시도 (30초)
                                    try:
                                        temp_img = self.driver.find_element(By.ID, "resultImgEl")
                                        temp_src = temp_img.get_attribute('src')
                                        if temp_src and temp_src.startswith('data:image/'):
                                            print(f"  ✅ iframe {i+1} base64 이미지 로딩 완료! (시도 {wait_attempt+1}/30)")
                                            result_img_found = True
                                            break
                                        else:
                                            print(f"  ⏳ iframe {i+1} 시도 {wait_attempt+1}/30 - 아직 로딩 중... src={temp_src[:50] if temp_src else 'None'}...")
                                    except:
                                        print(f"  ⏳ iframe {i+1} 시도 {wait_attempt+1}/30 - resultImgEl 아직 없음...")
                                    time.sleep(1)
                                
                                if not result_img_found:
                                    print(f"  ❌ iframe {i+1} - 30초 대기 후에도 base64 이미지 로딩 안됨")
                                
                                # 이미지가 확인된 경우에만 수집 진행
                                if result_img_found:
                                    try:
                                        print(f"  🔍 iframe {i+1}에서 확인된 resultImgEl 재검색...")
                                        result_img = self.driver.find_element(By.ID, "resultImgEl")
                                        print(f"  ✅ iframe {i+1}에서 resultImgEl 재발견!")
                                    except Exception as e1:
                                        print(f"  ❌ iframe {i+1} resultImgEl 재검색 실패: {e1}")
                                        result_img = None
                                else:
                                    # 혹시 모르니 한 번 더 시도
                                    try:
                                        print(f"  🔍 iframe {i+1} 최종 시도: resultImgEl 검색...")
                                        result_img = self.driver.find_element(By.ID, "resultImgEl")
                                        print(f"  ✅ iframe {i+1} 최종 시도 성공!")
                                    except Exception as e2:
                                        print(f"  ❌ iframe {i+1} 최종 시도 실패: {e2}")
                                        result_img = None
                                
                                # 방법 3: 모든 img 태그 확인 (디버깅용)
                                if not result_img:
                                    try:
                                        print(f"  🔍 방법3: iframe {i+1}에서 모든 img 태그 디버깅...")
                                        
                                                                                 # 먼저 iframe 내부 DOM 구조 확인
                                        try:
                                            page_title = self.driver.title
                                            page_url = self.driver.current_url
                                            print(f"    📄 iframe 내부 페이지 제목: {page_title}")
                                            print(f"    🌐 iframe 내부 URL: {page_url}")
                                            
                                            # HTML 구조 간단히 확인
                                            try:
                                                body_html = self.driver.execute_script("return document.body.innerHTML;")
                                                print(f"    🏗️ iframe body HTML 길이: {len(body_html)}자")
                                                if "resultImgEl" in body_html:
                                                    print("    ✅ body HTML에 'resultImgEl' 발견!")
                                                else:
                                                    print("    ⚠️ body HTML에 'resultImgEl' 없음")
                                            except:
                                                pass
                                        except:
                                            pass
                                        
                                        all_imgs = self.driver.find_elements(By.TAG_NAME, "img")
                                        print(f"  📊 iframe {i+1} 내부 img 태그 개수: {len(all_imgs)}개")
                                        
                                        # 모든 img 태그 상세 정보 출력
                                        for j, img in enumerate(all_imgs):
                                            try:
                                                img_id = img.get_attribute('id')
                                                img_class = img.get_attribute('class')
                                                img_src_temp = img.get_attribute('src')
                                                print(f"    img[{j}] id='{img_id}' class='{img_class}' src='{img_src_temp[:50] if img_src_temp else 'None'}...'")
                                                
                                                # resultImgEl ID를 가진 이미지 찾기
                                                if img_id == 'resultImgEl':
                                                    result_img = img
                                                    print(f"  ✅ 방법3 성공: iframe {i+1}에서 resultImgEl 발견!")
                                                    break
                                                # base64 이미지라면 일단 후보로 추가
                                                elif img_src_temp and img_src_temp.startswith('data:image/'):
                                                    print(f"    🎯 iframe {i+1} img[{j}] - base64 이미지 후보 발견!")
                                                    if not result_img:  # 첫 번째 base64 이미지를 사용
                                                        result_img = img
                                                        print(f"  🎯 iframe {i+1}에서 base64 이미지를 결과로 사용")
                                            except Exception as img_attr_error:
                                                print(f"    img[{j}] 속성 읽기 실패: {img_attr_error}")
                                                continue
                                                
                                        # 특정 셀렉터들로도 시도
                                        if not result_img:
                                            selectors_to_try = [
                                                "img[src^='data:image/']",  # base64 이미지
                                                "img[id*='result']",         # ID에 result가 포함된 이미지
                                                "img[id*='img']",           # ID에 img가 포함된 이미지
                                                "#resultImgEl",             # ID가 정확히 resultImgEl
                                                "img"                       # 모든 img 태그
                                            ]
                                            
                                            for selector in selectors_to_try:
                                                try:
                                                    imgs = self.driver.find_elements(By.CSS_SELECTOR, selector)
                                                    if imgs:
                                                        for candidate_img in imgs:
                                                            candidate_src = candidate_img.get_attribute('src')
                                                            if candidate_src and candidate_src.startswith('data:image/'):
                                                                result_img = candidate_img
                                                                print(f"  ✅ 셀렉터 '{selector}'로 base64 이미지 발견!")
                                                                break
                                                        if result_img:
                                                            break
                                                except Exception as selector_error:
                                                    print(f"    셀렉터 '{selector}' 시도 실패: {selector_error}")
                                                    continue
                                    except Exception as e3:
                                        print(f"  ❌ 방법3 실패: {e3}")
                                
                                # 이미지 src 추출
                                if result_img:
                                    try:
                                        img_src = result_img.get_attribute('src')
                                        print(f"  📊 iframe {i+1} resultImgEl src: {img_src[:100] if img_src else 'None'}...")
                                        
                                        if (img_src and 
                                            img_src.startswith('data:image/') and
                                            img_src not in image_data_list):
                                            print(f"✅ iframe {i+1}에서 새로운 base64 이미지 발견!")
                                            image_data_list.append(img_src)
                                            collected_this_round += 1
                                            print(f"📈 현재 수집된 이미지: {len(image_data_list)}/{count}개")
                                        elif img_src and img_src.startswith('data:image/'):
                                            print(f"⚠️ iframe {i+1} - 이미지는 있지만 이미 수집됨")
                                        elif img_src:
                                            print(f"⚠️ iframe {i+1} - 이미지가 base64가 아님: {img_src[:50]}...")
                                        else:
                                            print(f"⚠️ iframe {i+1} - src 속성이 비어있음")
                                            
                                    except Exception as src_error:
                                        print(f"  ❌ iframe {i+1} src 속성 읽기 실패: {src_error}")
                                else:
                                    print(f"  ❌ iframe {i+1}에서 resultImgEl을 찾을 수 없음")
                                
                                # outputIframeEl로 돌아가기 (다음 이미지 iframe 처리를 위해)
                                self.driver.switch_to.default_content()
                                # 다시 outputIframeEl로 전환
                                output_iframe = self.driver.find_element(By.ID, "outputIframeEl")
                                self.driver.switch_to.frame(output_iframe)
                                print(f"  🔙 iframe {i+1} 처리 완료 후 outputIframeEl로 복귀")
                                
                            except Exception as frame_error:
                                print(f"⚠️ iframe {i+1} 전체 처리 실패: {frame_error}")
                                try:
                                    self.driver.switch_to.default_content()
                                    # 다시 outputIframeEl로 전환
                                    output_iframe = self.driver.find_element(By.ID, "outputIframeEl")
                                    self.driver.switch_to.frame(output_iframe)
                                    print(f"  🔙 에러 복구: outputIframeEl로 복귀")
                                except:
                                    pass
                                continue
                        
                        print(f"🔄 이번 라운드에서 {collected_this_round}개 수집됨")
                        
                        # 요청한 개수만큼 찾았으면 루프 종료
                        if len(image_data_list) >= count:
                            print(f"✅ 요청한 {count}개 이미지 모두 발견!")
                            break
                        
                        # 5초 간격으로 다시 확인 (엔터키 입력 후 5초마다 이미지 개수 확인)
                        print(f"⏳ {count}개 중 {len(image_data_list)}개 발견. 5초 후 다시 확인... ({current_wait}/{max_wait_time}초)")
                        time.sleep(wait_interval)
                        current_wait += wait_interval
                        
                        # 빠른 수집을 위한 조건 완화
                        if len(image_data_list) >= min_required and current_wait >= 30:
                            # 최소 요구사항을 만족하고 30초 이상 기다렸으면 진행
                            print(f"⏰ 최소 요구사항 충족 ({len(image_data_list)}/{count}개). 진행합니다.")
                            break
                        elif len(image_data_list) == 0 and current_wait >= 60:
                            # 1분 기다려도 아무것도 없으면 중단
                            print(f"❌ 1분 대기 후에도 이미지를 찾을 수 없습니다.")
                            break
                        
                    except Exception as search_error:
                        print(f"⚠️ resultImgEl 이미지 검색 오류: {search_error}")
                        # resultImgEl이 없으면 아직 생성 중일 수 있음
                        time.sleep(wait_interval)
                        current_wait += wait_interval
                

                    
            
            except Exception as e:
                print(f"⚠️ 이미지 검색 실패: {e}")
            
            # 결과 확인 및 디버깅 정보 (백업 파일 방식)
            print(f"\n📊 최종 결과: {len(image_data_list)}개 이미지 데이터 발견 (요청: {count}개)")
            for i, data in enumerate(image_data_list, 1):
                print(f"  {i}. {data[:100]}...")
            
            if len(image_data_list) == 0:
                print("❌ 생성된 이미지를 찾을 수 없습니다.")
                
                # 최종 디버깅 정보 (새로운 사이트 구조에 맞게 수정)
                print("\n🔍 최종 디버깅 정보:")
                try:
                    # 페이지 내 모든 이미지 확인
                    all_images = self.driver.find_elements(By.TAG_NAME, "img")
                    print(f"📊 페이지 내 전체 img 태그: {len(all_images)}개")
                    
                    # base64 이미지만 필터링
                    base64_images = []
                    for img in all_images:
                        try:
                            src = img.get_attribute('src')
                            if src and src.startswith('data:image/'):
                                base64_images.append(src)
                        except:
                            continue
                    
                    print(f"📊 base64 이미지: {len(base64_images)}개")
                    
                    # 처음 3개만 출력
                    for i, src in enumerate(base64_images[:3], 1):
                        print(f"  이미지 {i}: {src[:100]}...")
                        
                except Exception as debug_error:
                    print(f"⚠️ 디버깅 정보 수집 실패: {debug_error}")
                
                return False
            
            # 요청한 개수보다 적으면 경고
            if len(image_data_list) < count:
                print(f"⚠️ 요청한 {count}개보다 적은 {len(image_data_list)}개만 발견되었습니다.")
            
            # 정확히 요청한 개수만큼만 처리
            final_image_list = image_data_list[:count]
            print(f"📥 {len(final_image_list)}개 이미지 FTP 저장 시작...")
            
            # base64 이미지 데이터를 FTP에 저장
            timestamp = int(time.time())
            success_count = 0
            uploaded_images = []
            
            for i, image_data in enumerate(final_image_list, 1):
                try:
                    print(f"📥 이미지 {i}/{len(final_image_list)} 처리 중...")
                    
                    # 파일명 생성
                    random_id = ''.join(random.choices('abcdefghijklmnopqrstuvwxyz0123456789', k=6))
                    filename = f"character_{timestamp}_{i}_{random_id}"
                    
                    # FTP 업로드 시도
                    upload_result = self.upload_to_cdn(image_data, filename)
                    
                    if upload_result["success"]:
                        # 응답용 이미지 정보
                        img_info = {
                            "id": f"img_{i}",
                            "url": upload_result["url"],
                            "filename": upload_result["filename"],
                            "size_kb": upload_result["size"] // 1024,
                            "method": upload_result.get("method", "FTP")
                        }
                        
                        uploaded_images.append(img_info)
                        
                        method = upload_result.get("method", "FTP")
                        print(f"✅ 이미지 {i} 처리 완료 ({method}): {upload_result['filename']}")
                        success_count += 1
                    else:
                        print(f"❌ 이미지 {i} 업로드 실패")
                    
                except Exception as e:
                    print(f"❌ 이미지 {i} 처리 실패: {e}")
                    continue
            
            print(f"🎉 이미지 처리 완료! 성공: {success_count}/{len(final_image_list)} (요청: {count}개)")
            
            # 업로드된 이미지 정보를 인스턴스 변수에 저장
            self.uploaded_images = uploaded_images
            
            return success_count > 0
            
        except Exception as e:
            print(f"❌ 이미지 처리 실패: {e}")
            try:
                self.driver.switch_to.default_content()
            except:
                pass
            return False
    
    def generate_with_params(self, prompt, shape="portrait", count=2, nprompt="", tprompt="", check_cancelled=None):
        """API 요청용: 파라미터를 받아서 이미지 생성"""
        if not self.setup_driver():
            return {
                "status": "failed",
                "error": "드라이버 초기화 실패",
                "images": [],
                "translated_prompt": None
            }
        
        try:
            # 취소 확인 1차 (드라이버 초기화 후)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 드라이버 초기화 후")
                return {
                    "status": "cancelled",
                    "error": "작업이 취소되었습니다",
                    "images": [],
                    "translated_prompt": None
                }
            
            # 업로드된 이미지 정보 초기화
            self.uploaded_images = []
            
            # count 유효성 검사
            if not (1 <= count <= 6):
                return {
                    "status": "failed",
                    "error": f"count는 1-6 사이여야 합니다. 요청된 값: {count}",
                    "images": [],
                    "translated_prompt": None
                }
            
            # 부정 프롬프트 처리 (비어있으면 기본값 사용)
            final_negative_prompt = nprompt.strip() if nprompt.strip() else "nsfw, sexual organs, genitals"
            
            # 시스템 프롬프트 처리 (비어있으면 None으로 전달하여 기본값 사용)
            final_system_prompt = tprompt.strip() if tprompt.strip() else None
            
            # 취소 확인 2차 (페이지 이동 전)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 페이지 이동 전")
                return {
                    "status": "cancelled",
                    "error": "작업이 취소되었습니다",
                    "images": [],
                    "translated_prompt": None
                }
            
            # 페이지 이동
            if not self.navigate_to_perchance(check_cancelled):
                return {
                    "status": "failed",
                    "error": "페이지 로딩 실패",
                    "images": [],
                    "translated_prompt": None
                }
            
            # 취소 확인 3차 (페이지 로딩 후)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 페이지 로딩 후")
                return {
                    "status": "cancelled",
                    "error": "작업이 취소되었습니다",
                    "images": [],
                    "translated_prompt": None
                }
            
            print(f"🎨 API 요청 처리:")
            print(f"  - 프롬프트: {prompt}")
            print(f"  - Shape: {shape}")
            print(f"  - 요청 개수: {count}개")
            print(f"  - 스타일: no_style (고정)")
            print(f"  - 부정 프롬프트: {final_negative_prompt}")
            print(f"  - 번역 시스템 프롬프트: {'커스텀' if final_system_prompt else '기본값'}")
            
            # 미리 번역 수행 (응답에 포함시키기 위해)
            translated_prompt = self.translate_to_english(prompt, final_system_prompt)
            print(f"🌐 번역된 프롬프트: {translated_prompt}")
                
            # 취소 확인 4차 (번역 후)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 번역 후")
                return {
                    "status": "cancelled",
                    "error": "작업이 취소되었습니다",
                    "images": [],
                    "translated_prompt": translated_prompt
                }
                
            # 설정 적용 및 텍스트 입력
            if not self.input_text_and_enter(
                description=prompt, 
                shape=shape, 
                negative_prompt=final_negative_prompt,
                art_style="no_style"
            ):
                return {
                    "status": "failed", 
                    "error": "텍스트 입력 실패",
                    "images": [],
                    "translated_prompt": translated_prompt
                }
            
            # 취소 확인 5차 (텍스트 입력 후)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 텍스트 입력 후")
                return {
                    "status": "cancelled",
                    "error": "작업이 취소되었습니다",
                    "images": [],
                    "translated_prompt": translated_prompt
                }
            
            # count 개수만큼 이미지 생성 및 저장
            if not self.download_count_images(count, check_cancelled):
                return {
                    "status": "failed",
                    "error": "이미지 생성 실패", 
                    "images": [],
                    "translated_prompt": translated_prompt
                }
            
            # 취소 확인 6차 (이미지 생성 후)
            if check_cancelled and check_cancelled():
                print("🚫 작업 취소됨 - 이미지 생성 후")
                return {
                    "status": "cancelled",
                    "error": "작업이 취소되었습니다",
                    "images": [],
                    "translated_prompt": translated_prompt
                }
            
            # 실제 저장된 이미지 정보 반환
            return {
                "status": "completed",
                "message": f"{len(self.uploaded_images)}개 이미지 생성 및 저장 완료",
                "images": self.uploaded_images,
                "translated_prompt": translated_prompt,
                "metadata": {
                    "prompt": prompt,
                    "shape": shape,
                    "style": "no_style",
                    "negative_prompt": final_negative_prompt,
                    "system_prompt_type": "custom" if final_system_prompt else "default",
                    "requested_count": count,
                    "generated_count": len(self.uploaded_images)
                }
            }
            
        except Exception as e:
            print(f"❌ API 요청 처리 오류: {e}")
            return {
                "status": "failed",
                "error": str(e),
                "images": [],
                "translated_prompt": getattr(self, 'translated_prompt', None)
            }
        finally:
            # 강력한 드라이버 정리
            self.cleanup_driver()

    def delete_from_cdn(self, image_urls):
        """FTP에서 이미지 파일들을 삭제"""
        try:
            print(f"🗑️ FTP 이미지 삭제 시작: {len(image_urls)}개 파일")
            
            # FTP 연결 정보 확인
            if not CDN_CONFIG["ftp_user"] or not CDN_CONFIG["ftp_pass"]:
                print("⚠️ FTP 인증 정보가 설정되지 않음")
                return {
                    "success": False,
                    "error": "FTP 인증 정보가 설정되지 않음",
                    "deleted_files": [],
                    "failed_files": image_urls
                }
            
            deleted_files = []
            failed_files = []
            
            # FTP 연결
            ftp = None
            try:
                print(f"🔗 FTP 서버에 연결 중: {CDN_CONFIG['ftp_host']}")
                
                ftp = ftplib.FTP()
                ftp.connect(CDN_CONFIG["ftp_host"], CDN_CONFIG["ftp_port"])
                ftp.login(CDN_CONFIG["ftp_user"], CDN_CONFIG["ftp_pass"])
                
                # 패시브 모드 설정
                if CDN_CONFIG["passive_mode"]:
                    ftp.set_pasv(True)
                
                print("✅ FTP 연결 성공")
                
                # 업로드 디렉토리로 이동
                upload_path = CDN_CONFIG["ftp_upload_path"].strip('/')
                if upload_path:
                    try:
                        ftp.cwd('/')  # 루트로 이동
                        for folder in upload_path.split('/'):
                            if folder:
                                ftp.cwd(folder)
                    except Exception as path_error:
                        print(f"⚠️ 경로 설정 실패: {path_error}")
                
                # 각 URL에서 파일명 추출 후 삭제
                for url in image_urls:
                    try:
                        # URL에서 파일명 추출
                        if url.startswith(CDN_CONFIG["base_url"]):
                            filename = url[len(CDN_CONFIG["base_url"]):]
                            print(f"🎯 삭제 대상 파일: {filename}")
                            
                            # FTP에서 파일 삭제
                            try:
                                ftp.delete(filename)
                                print(f"✅ 파일 삭제 성공: {filename}")
                                deleted_files.append({
                                    "url": url,
                                    "filename": filename,
                                    "status": "deleted"
                                })
                            except ftplib.error_perm as ftp_perm_error:
                                if "550" in str(ftp_perm_error):  # 파일이 존재하지 않음
                                    print(f"⚠️ 파일이 존재하지 않음: {filename}")
                                    failed_files.append({
                                        "url": url,
                                        "filename": filename,
                                        "error": "파일이 존재하지 않음",
                                        "status": "not_found"
                                    })
                                else:
                                    print(f"❌ 파일 삭제 실패 (권한): {filename} - {ftp_perm_error}")
                                    failed_files.append({
                                        "url": url,
                                        "filename": filename,
                                        "error": str(ftp_perm_error),
                                        "status": "permission_error"
                                    })
                            except Exception as delete_error:
                                print(f"❌ 파일 삭제 실패: {filename} - {delete_error}")
                                failed_files.append({
                                    "url": url,
                                    "filename": filename,
                                    "error": str(delete_error),
                                    "status": "delete_error"
                                })
                        else:
                            print(f"⚠️ 올바르지 않은 URL 형식: {url}")
                            failed_files.append({
                                "url": url,
                                "filename": None,
                                "error": "올바르지 않은 URL 형식",
                                "status": "invalid_url"
                            })
                            
                    except Exception as url_error:
                        print(f"❌ URL 처리 오류: {url} - {url_error}")
                        failed_files.append({
                            "url": url,
                            "filename": None,
                            "error": str(url_error),
                            "status": "url_error"
                        })
                
                # 결과 반환
                total_requested = len(image_urls)
                total_deleted = len(deleted_files)
                total_failed = len(failed_files)
                
                print(f"📊 삭제 결과: 요청 {total_requested}개, 성공 {total_deleted}개, 실패 {total_failed}개")
                
                return {
                    "success": total_deleted > 0,
                    "message": f"{total_deleted}개 파일 삭제 완료 (실패: {total_failed}개)",
                    "deleted_files": deleted_files,
                    "failed_files": failed_files,
                    "summary": {
                        "total_requested": total_requested,
                        "total_deleted": total_deleted,
                        "total_failed": total_failed,
                        "success_rate": f"{(total_deleted/total_requested*100):.1f}%" if total_requested > 0 else "0%"
                    }
                }
                
            except ftplib.all_errors as ftp_error:
                print(f"❌ FTP 연결 오류: {ftp_error}")
                return {
                    "success": False,
                    "error": f"FTP 연결 오류: {str(ftp_error)}",
                    "deleted_files": [],
                    "failed_files": [{"url": url, "filename": None, "error": "FTP 연결 실패", "status": "ftp_error"} for url in image_urls]
                }
                
            except Exception as general_error:
                print(f"❌ 일반 오류: {general_error}")
                return {
                    "success": False,
                    "error": str(general_error),
                    "deleted_files": [],
                    "failed_files": [{"url": url, "filename": None, "error": str(general_error), "status": "general_error"} for url in image_urls]
                }
                
            finally:
                # FTP 연결 종료
                if ftp:
                    try:
                        ftp.quit()
                        print("🔐 FTP 연결 종료")
                    except:
                        try:
                            ftp.close()
                        except:
                            pass
                            
        except Exception as e:
            print(f"❌ 삭제 작업 중 치명적 오류: {e}")
            return {
                "success": False,
                "error": str(e),
                "deleted_files": [],
                "failed_files": [{"url": url, "filename": None, "error": str(e), "status": "fatal_error"} for url in image_urls]
            }

if __name__ == "__main__":
    print("🎨 Perchance 캐릭터 생성기 (새로운 사이트 버전)")
    generator = HybridGenerator()
    
    # 테스트
    result = generator.generate_with_params("beautiful woman, 25 years old, beach", "portrait", 2)
    print(f"결과: {result}") 