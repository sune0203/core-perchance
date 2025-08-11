from fastapi import FastAPI, HTTPException, Form, BackgroundTasks, Query
from typing import Optional, List
import uvicorn
import os
import json
from hybrid_generator_sec import HybridGenerator
from datetime import datetime
import traceback
from pydantic import BaseModel
import requests
import asyncio
import threading
import uuid
from urllib.parse import quote

app = FastAPI(
    title="VM Character Generator API (SEC)",
    description="Perchance 캐릭터 이미지 생성 VM 서버 (새로운 사이트용)",
    version="2.0.0"
)

# 작업 상태 추적을 위한 전역 딕셔너리
active_tasks = {}  # {task_id: {"status": "processing", "cancelled": False, "generator": None, "thread": None}}

# 추가: uniq 값으로 진행 중인 작업을 추적하는 딕셔너리
active_uniq_tasks = {}  # {uniq: {"key": "abc123", "start_time": datetime, "status": "processing"}}

# Shape 매핑 테이블 (숫자 → shape 변환)
SHAPE_MAPPING = {
    "1": "portrait",
    "2": "square", 
    "3": "landscape"
}

# 이미지 삭제 요청 모델
class DeleteImagesRequest(BaseModel):
    images: List[str]  # 삭제할 이미지 URL 리스트

# 비동기 생성 요청 모델 (내부 처리용)
class AsyncGenerateRequest(BaseModel):
    key: str  # 작업 고유 번호
    uniq: str  # 회원 디비 색인번호
    callback: str  # 콜백 URL
    prompt: str  # 캐릭터 생성 프롬프트
    ratio: str  # 이미지 비율 (1=portrait, 2=square, 3=landscape)
    count: int = 2  # 생성할 이미지 개수 (1-6)
    nprompt: str = ""  # 부정 프롬프트 (비어있으면 기본값 사용)
    tprompt: str = ""  # GPT-4o 번역용 시스템 프롬프트 (비어있으면 기본값 사용)

def send_callback(callback_url: str, response_data: dict):
    """콜백 URL로 결과를 전송하는 함수 (POST 방식 + Form 데이터)"""
    
    try:
        # Form 데이터 준비
        key = response_data.get('key', '')
        uniq = response_data.get('uniq', '')
        
        # JSON 데이터를 문자열로 변환
        json_data = json.dumps(response_data, ensure_ascii=False)
        
        # Form 데이터 생성
        form_data = {
            'key': key,
            'uniq': uniq,
            'json': json_data
        }
        
        print(f"📞 콜백 전송: {callback_url} (KEY: {key}, State: {response_data.get('state')})")
        
        # 콜백 요청 전송 (POST 방식, Form 데이터, 5초 타임아웃)
        response = requests.post(
            callback_url,
            data=form_data,
            timeout=5
        )
        
        # 간단한 응답 로그만 출력
        if response.status_code == 200:
            print(f"✅ 콜백 전송 성공 (상태: {response.status_code})")
        else:
            print(f"⚠️ 콜백 전송 실패 (상태: {response.status_code})")
            
    except requests.exceptions.Timeout:
        print(f"❌ 콜백 전송 타임아웃: {callback_url}")
    except requests.exceptions.RequestException as e:
        print(f"❌ 콜백 전송 오류: {callback_url} - {e}")
    except Exception as e:
        print(f"❌ 콜백 전송 치명적 오류: {e}")

def background_generate_task(request: AsyncGenerateRequest):
    """백그라운드에서 이미지 생성을 처리하는 함수"""
    start_time = datetime.now()
    generator = None
    
    try:
        print(f"🎨 백그라운드 이미지 생성 시작 (KEY: {request.key}, UNIQ: {request.uniq})")
        
        # 작업 상태를 active_tasks에 등록 (key를 딕셔너리 키로 사용)
        active_tasks[request.key] = {
            "status": "processing",
            "cancelled": False,
            "generator": None,
            "thread": threading.current_thread(),
            "start_time": start_time,
            "callback": request.callback,  # 콜백 URL 저장
            "prompt": request.prompt,  # 프롬프트도 저장 (콜백용)
            "uniq": request.uniq,  # 회원 디비 색인번호 저장
            "callback_sent": False  # 콜백 전송 여부 플래그
        }
        
        # uniq 값으로 진행 중인 작업 등록
        active_uniq_tasks[request.uniq] = {
            "key": request.key,
            "start_time": start_time,
            "status": "processing"
        }
        print(f"📋 UNIQ 작업 등록 완료 (UNIQ: {request.uniq}, KEY: {request.key})")
        
        # 취소 확인 함수
        def check_cancelled():
            return active_tasks.get(request.key, {}).get("cancelled", False)
        
        # 진행중 상태 콜백 전송
        processing_response = {
            "key": request.key,
            "uniq": request.uniq,
            "callback": request.callback,
            "state": "processing",
            "data": {
                "translation": {
                    "original": request.prompt,
                    "translated": None
                }
            },
            "error": None,
            "message": "이미지 생성이 진행 중입니다.",
            "processing_time_seconds": 0
        }
        send_callback(request.callback, processing_response)
        
        # 취소 확인 1차
        if check_cancelled():
            print(f"🚫 작업 취소됨 (KEY: {request.key}, UNIQ: {request.uniq}) - 초기 단계")
            return
        
        # ratio 유효성 검사
        if request.ratio not in SHAPE_MAPPING:
            error_response = {
                "key": request.key,
                "uniq": request.uniq,
                "callback": request.callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": request.prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "INVALID_RATIO",
                    "message": f"올바르지 않은 ratio 값입니다. 사용 가능한 값: {list(SHAPE_MAPPING.keys())}",
                    "details": f"요청된 값: {request.ratio}"
                },
                "message": "잘못된 ratio 파라미터입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
            send_callback(request.callback, error_response)
            return
        
        # count 유효성 검사
        if not (1 <= request.count <= 6):
            error_response = {
                "key": request.key,
                "uniq": request.uniq,
                "callback": request.callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": request.prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "INVALID_COUNT",
                    "message": "count는 1-6 사이의 값이어야 합니다.",
                    "details": f"요청된 값: {request.count}"
                },
                "message": "잘못된 count 파라미터입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
            send_callback(request.callback, error_response)
            return
        
        # 취소 확인 2차
        if check_cancelled():
            print(f"🚫 작업 취소됨 (KEY: {request.key}, UNIQ: {request.uniq}) - 유효성 검사 후")
            return
        
        # ratio를 shape로 변환
        shape = SHAPE_MAPPING[request.ratio]
        print(f"✅ Shape 변환: {request.ratio} → {shape}")
        
        # 이미지 생성 (취소 지원)
        generator = HybridGenerator()
        
        # generator를 active_tasks에 저장 (취소 시 드라이버 정리용)
        active_tasks[request.key]["generator"] = generator
        
        # 취소 확인 3차 (드라이버 초기화 전)
        if check_cancelled():
            print(f"🚫 작업 취소됨 (KEY: {request.key}, UNIQ: {request.uniq}) - 생성 시작 전")
            if generator:
                generator.cleanup_driver()
            return
        
        result = generator.generate_with_params(
            prompt=request.prompt,
            shape=shape,
            count=request.count,
            nprompt=request.nprompt,
            tprompt=request.tprompt,
            check_cancelled=check_cancelled
        )
        
        # 취소 확인 4차 (생성 완료 후)
        if check_cancelled():
            print(f"🚫 작업 취소됨 (KEY: {request.key}, UNIQ: {request.uniq}) - 생성 완료 후")
            if generator:
                generator.cleanup_driver()
            return
        
        # 처리 시간 계산
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        print(f"⏰ 백그라운드 처리 시간: {processing_time:.2f}초")
        print(f"📊 백그라운드 생성 결과: {result['status']}")
        
        if result["status"] == "completed":
            # 완전 성공
            if len(result["images"]) == request.count:
                success_response = {
                    "key": request.key,
                    "uniq": request.uniq,
                    "callback": request.callback,
                    "state": "completed",
                    "data": {
                        "images": result["images"],
                        "translation": {
                            "original": request.prompt,
                            "translated": result.get("translated_prompt", request.prompt)
                        },
                        "metadata": {
                            "prompt": request.prompt,
                            "shape": shape,
                            "ratio": int(request.ratio),
                            "requested_count": request.count,
                            "generated_count": len(result["images"]),
                            "timestamp": start_time.isoformat()
                        }
                    },
                    "error": None,
                    "message": "이미지 생성이 성공적으로 완료되었습니다.",
                    "processing_time_seconds": processing_time
                }
                send_callback(request.callback, success_response)
            # 부분 성공
            else:
                partial_response = {
                    "key": request.key,
                    "uniq": request.uniq,
                    "callback": request.callback,
                    "state": "completed",
                    "data": {
                        "images": result["images"],
                        "translation": {
                            "original": request.prompt,
                            "translated": result.get("translated_prompt", request.prompt)
                        },
                        "metadata": {
                            "prompt": request.prompt,
                            "shape": shape,
                            "ratio": int(request.ratio),
                            "requested_count": request.count,
                            "generated_count": len(result["images"]),
                            "timestamp": start_time.isoformat()
                        }
                    },
                    "error": {
                        "code": "PARTIAL_SUCCESS",
                        "message": f"요청한 {request.count}개 중 {len(result['images'])}개만 생성되었습니다.",
                        "details": f"부족한 개수: {request.count - len(result['images'])}개"
                    },
                    "message": f"이미지 생성이 부분적으로 완료되었습니다. ({len(result['images'])}/{request.count}개)",
                    "processing_time_seconds": processing_time
                }
                send_callback(request.callback, partial_response)
        else:
            # 완전 실패
            failure_response = {
                "key": request.key,
                "uniq": request.uniq,
                "callback": request.callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": request.prompt,
                        "translated": result.get("translated_prompt", None)
                    }
                },
                "error": {
                    "code": "GENERATION_FAILED",
                    "message": result.get("error", "이미지 생성 중 알 수 없는 오류가 발생했습니다."),
                    "details": "백그라운드 생성 과정에서 실패"
                },
                "message": "이미지 생성이 실패했습니다.",
                "processing_time_seconds": processing_time
            }
            send_callback(request.callback, failure_response)
        
    except Exception as e:
        print(f"❌ 백그라운드 작업 오류 (KEY: {request.key}, UNIQ: {request.uniq}): {e}")
        traceback.print_exc()
        
        # 오류 응답 전송 (콜백이 아직 전송되지 않았을 때만)
        task_info = active_tasks.get(request.key, {})
        if not task_info.get("callback_sent", False):
            error_response = {
                "key": request.key,
                "uniq": request.uniq,
                "callback": request.callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": request.prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "BACKGROUND_ERROR",
                    "message": str(e),
                    "details": "백그라운드 작업 처리 중 예외 발생"
                },
                "message": "백그라운드 이미지 생성 중 오류가 발생했습니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
            send_callback(request.callback, error_response)
            
            # 콜백 전송 완료 표시
            if request.key in active_tasks:
                active_tasks[request.key]["callback_sent"] = True
    
    finally:
        # 작업 완료 후 정리
        try:
            if generator:
                generator.cleanup_driver()
                print(f"🧹 백그라운드 드라이버 정리 완료 (KEY: {request.key})")
        except Exception as cleanup_error:
            print(f"⚠️ 백그라운드 드라이버 정리 오류: {cleanup_error}")
        
        # active_tasks에서 제거
        if request.key in active_tasks:
            del active_tasks[request.key]
            print(f"📋 작업 상태 정리 완료 (KEY: {request.key})")
        
        # active_uniq_tasks에서 제거
        if request.uniq in active_uniq_tasks:
            del active_uniq_tasks[request.uniq]
            print(f"📋 UNIQ 작업 정리 완료 (UNIQ: {request.uniq})")
        
        print(f"🏁 백그라운드 작업 완전 종료 (KEY: {request.key}, UNIQ: {request.uniq})")

@app.get("/")
async def root():
    """API 루트 엔드포인트"""
    return {
        "message": "VM Character Generator API (SEC)",
        "version": "2.0.0",
        "description": "Perchance 캐릭터 이미지 생성 VM 서버 (새로운 사이트용)",
        "endpoints": {
            "GET /": "API 정보",
            "GET /health": "서버 상태 확인",
            "GET /shapes": "사용 가능한 shape 목록",
            "POST /generate": "동기 이미지 생성",
            "POST /delete_images": "FTP 이미지 삭제",
            "POST /suc/generator": "비동기 이미지 생성 (POST + Form 데이터)",
            "POST /cancel": "작업 취소 (POST + Form 데이터)",
            "POST /test/callback": "콜백 전송 테스트 (특정 URL로 테스트 데이터 전송)",
            "POST /test/receive_callback": "콜백 수신 테스트 (POST + Form 데이터로 받음)",
            "GET /debug/active_tasks": "현재 진행 중인 작업 상태 확인"
        },
        "status": "running"
    }

@app.get("/health")
async def health_check():
    """헬스 체크 엔드포인트"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "service": "vm-character-generator-sec"
    }

@app.get("/shapes")
async def get_shapes():
    """사용 가능한 shape 정보 반환"""
    return {
        "shapes": SHAPE_MAPPING,
        "description": "1=portrait, 2=square, 3=landscape"
    }

@app.post("/generate")
async def generate_character(
    prompt: str = Form(..., description="캐릭터 생성 프롬프트"),
    ratio: str = Form(..., description="이미지 비율 (1=portrait, 2=square, 3=landscape)"),
    count: int = Form(default=2, description="생성할 이미지 개수 (1-6)"),
    nprompt: str = Form(default="", description="부정 프롬프트 (비어있으면 기본값 사용)"),
    tprompt: str = Form(default="", description="GPT-4o 번역용 시스템 프롬프트 (비어있으면 기본값 사용)")
):
    """캐릭터 이미지 생성 API"""
    start_time = datetime.now()
    
    try:
        print(f"🎨 이미지 생성 요청 시작:")
        print(f"  - 프롬프트: {prompt}")
        print(f"  - Ratio: {ratio}")
        print(f"  - 생성 개수: {count}개")
        print(f"  - 부정 프롬프트: {nprompt if nprompt else '(기본값 사용)'}")
        print(f"  - 번역 시스템 프롬프트: {tprompt if tprompt else '(기본값 사용)'}")
        
        # ratio 유효성 검사
        if ratio not in SHAPE_MAPPING:
            return {
                "status": "error",
                "success": False,
                "data": None,
                "error": {
                    "code": "INVALID_RATIO",
                    "message": f"올바르지 않은 ratio 값입니다. 사용 가능한 값: {list(SHAPE_MAPPING.keys())}",
                    "details": f"요청된 값: {ratio}"
                },
                "message": "잘못된 ratio 파라미터입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # count 유효성 검사
        if not (1 <= count <= 6):
            return {
                "status": "error",
                "success": False,
                "data": None,
                "error": {
                    "code": "INVALID_COUNT",
                    "message": "count는 1-6 사이의 값이어야 합니다.",
                    "details": f"요청된 값: {count}"
                },
                "message": "잘못된 count 파라미터입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # ratio를 shape로 변환
        shape = SHAPE_MAPPING[ratio]
        print(f"✅ Shape 변환: {ratio} → {shape}")
        
        # 이미지 생성
        generator = HybridGenerator()
        result = generator.generate_with_params(
            prompt=prompt,
            shape=shape,
            count=count,
            nprompt=nprompt,
            tprompt=tprompt
        )
        
        # 처리 시간 계산
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        print(f"⏰ 처리 시간: {processing_time:.2f}초")
        print(f"📊 생성 결과: {result['status']}")
        
        if result["status"] == "completed":
            # 완전 성공
            if len(result["images"]) == count:
                response = {
                    "status": "success",
                    "success": True,
                    "data": {
                        "images": result["images"],
                        "translation": {
                            "original": prompt,
                            "translated": result.get("translated_prompt", prompt)
                        },
                        "metadata": {
                            "prompt": prompt,
                            "shape": shape,
                            "ratio": int(ratio),
                            "requested_count": count,
                            "generated_count": len(result["images"]),
                            "timestamp": start_time.isoformat()
                        }
                    },
                    "error": None,
                    "message": "이미지 생성이 성공적으로 완료되었습니다.",
                    "processing_time_seconds": processing_time
                }
                print(f"✅ 완전 성공 응답 준비 완료")
                return response
            # 부분 성공
            else:
                response = {
                    "status": "partial_success",
                    "success": True,
                    "data": {
                        "images": result["images"],
                        "translation": {
                            "original": prompt,
                            "translated": result.get("translated_prompt", prompt)
                        },
                        "metadata": {
                            "prompt": prompt,
                            "shape": shape,
                            "ratio": int(ratio),
                            "requested_count": count,
                            "generated_count": len(result["images"]),
                            "timestamp": start_time.isoformat()
                        }
                    },
                    "error": {
                        "code": "PARTIAL_GENERATION",
                        "message": "요청한 이미지 중 일부만 생성되었습니다.",
                        "details": f"{count}개 요청 중 {len(result['images'])}개만 성공"
                    },
                    "message": "일부 이미지가 성공적으로 생성되었습니다.",
                    "processing_time_seconds": processing_time
                }
                print(f"⚠️ 부분 성공 응답 준비 완료")
                return response
        else:
            # 완전 실패
            response = {
                "status": "error",
                "success": False,
                "data": {
                    "translation": {
                        "original": prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "GENERATION_FAILED",
                    "message": "이미지 생성 중 오류가 발생했습니다.",
                    "details": result.get("error", "Unknown error")
                },
                "message": "이미지 생성에 실패했습니다.",
                "processing_time_seconds": processing_time
            }
            print(f"❌ 실패 응답 준비 완료")
            return response
            
    except Exception as e:
        print(f"❌ 예상치 못한 오류: {e}")
        print(f"📋 오류 상세: {traceback.format_exc()}")
        
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        response = {
            "status": "error",
            "success": False,
            "data": {
                "translation": {
                    "original": prompt,
                    "translated": None
                }
            },
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "서버 내부 오류가 발생했습니다.",
                "details": str(e)
            },
            "message": "서버 오류로 인해 요청을 처리할 수 없습니다.",
            "processing_time_seconds": processing_time
        }
        
        return response

@app.post("/delete_images")
async def delete_images(request: DeleteImagesRequest):
    """FTP에서 이미지 파일들을 삭제하는 API"""
    start_time = datetime.now()
    
    try:
        print(f"🗑️ 이미지 삭제 요청 시작:")
        print(f"  - 삭제 요청 개수: {len(request.images)}개")
        for i, url in enumerate(request.images, 1):
            print(f"  - 이미지 {i}: {url}")
        
        # 빈 리스트 검증
        if not request.images:
            return {
                "status": "error",
                "success": False,
                "data": None,
                "error": {
                    "code": "EMPTY_LIST",
                    "message": "삭제할 이미지 URL이 제공되지 않았습니다.",
                    "details": "images 리스트가 비어있습니다."
                },
                "message": "삭제할 이미지가 없습니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # URL 형식 기본 검증
        invalid_urls = []
        for url in request.images:
            if not url.startswith("https://coresolution1.smilecast.co.kr/images/dipseek/"):
                invalid_urls.append(url)
        
        if invalid_urls:
            return {
                "status": "error",
                "success": False,
                "data": None,
                "error": {
                    "code": "INVALID_URL_FORMAT",
                    "message": "올바르지 않은 URL 형식이 포함되어 있습니다.",
                    "details": f"잘못된 URL 개수: {len(invalid_urls)}개",
                    "invalid_urls": invalid_urls
                },
                "message": "잘못된 URL 형식이 포함되어 있습니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # HybridGenerator를 통해 FTP 삭제 실행
        generator = HybridGenerator()
        delete_result = generator.delete_from_cdn(request.images)
        
        # 처리 시간 계산
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        print(f"⏰ 처리 시간: {processing_time:.2f}초")
        print(f"📊 삭제 결과: {'성공' if delete_result['success'] else '실패'}")
        
        if delete_result["success"]:
            # 전체 성공 또는 부분 성공
            if len(delete_result["failed_files"]) == 0:
                # 완전 성공
                response = {
                    "status": "success",
                    "success": True,
                    "data": {
                        "deleted_files": delete_result["deleted_files"],
                        "failed_files": delete_result["failed_files"],
                        "summary": delete_result["summary"]
                    },
                    "error": None,
                    "message": delete_result["message"],
                    "processing_time_seconds": processing_time
                }
                print(f"✅ 완전 성공 응답 준비 완료")
                return response
            else:
                # 부분 성공
                response = {
                    "status": "partial_success",
                    "success": True,
                    "data": {
                        "deleted_files": delete_result["deleted_files"],
                        "failed_files": delete_result["failed_files"],
                        "summary": delete_result["summary"]
                    },
                    "error": {
                        "code": "PARTIAL_DELETION",
                        "message": "일부 파일 삭제에 실패했습니다.",
                        "details": f"성공: {len(delete_result['deleted_files'])}개, 실패: {len(delete_result['failed_files'])}개"
                    },
                    "message": delete_result["message"],
                    "processing_time_seconds": processing_time
                }
                print(f"⚠️ 부분 성공 응답 준비 완료")
                return response
        else:
            # 완전 실패
            response = {
                "status": "error",
                "success": False,
                "data": {
                    "deleted_files": delete_result["deleted_files"],
                    "failed_files": delete_result["failed_files"],
                    "summary": delete_result.get("summary", {
                        "total_requested": len(request.images),
                        "total_deleted": 0,
                        "total_failed": len(request.images),
                        "success_rate": "0%"
                    })
                },
                "error": {
                    "code": "DELETION_FAILED",
                    "message": "모든 파일 삭제에 실패했습니다.",
                    "details": delete_result.get("error", "알 수 없는 오류")
                },
                "message": "파일 삭제에 실패했습니다.",
                "processing_time_seconds": processing_time
            }
            print(f"❌ 실패 응답 준비 완료")
            return response
            
    except Exception as e:
        print(f"❌ 예상치 못한 오류: {e}")
        print(f"📋 오류 상세: {traceback.format_exc()}")
        
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        response = {
            "status": "error",
            "success": False,
            "data": {
                "deleted_files": [],
                "failed_files": [{"url": url, "filename": None, "error": str(e), "status": "server_error"} for url in request.images],
                "summary": {
                    "total_requested": len(request.images),
                    "total_deleted": 0,
                    "total_failed": len(request.images),
                    "success_rate": "0%"
                }
            },
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "서버 내부 오류가 발생했습니다.",
                "details": str(e)
            },
            "message": "서버 오류로 인해 요청을 처리할 수 없습니다.",
            "processing_time_seconds": processing_time
        }
        
        return response

@app.post("/suc/generator")
async def async_generate_character(
    key: str = Form(..., description="작업 고유 번호"),
    uniq: str = Form(..., description="회원 디비 색인번호"),
    callback: str = Form(..., description="콜백 URL"),
    prompt: str = Form(..., description="캐릭터 생성 프롬프트"),
    ratio: str = Form(..., description="이미지 비율 (1=portrait, 2=square, 3=landscape)"),
    count: int = Form(default=2, description="생성할 이미지 개수 (1-6)"),
    nprompt: str = Form(default="", description="부정 프롬프트 (비어있으면 기본값 사용)"),
    tprompt: str = Form(default="", description="GPT-4o 번역용 시스템 프롬프트 (비어있으면 기본값 사용)")
):
    """비동기 캐릭터 이미지 생성 API (POST + Form 데이터)"""
    start_time = datetime.now()
    
    try:
        print(f"🚀 비동기 이미지 생성 요청 수신:")
        print(f"  - KEY: {key}")
        print(f"  - UNIQ: {uniq}")
        print(f"  - 콜백 URL: {callback}")
        print(f"  - 프롬프트: {prompt}")
        print(f"  - Ratio: {ratio}")
        print(f"  - 생성 개수: {count}개")
        print(f"  - 부정 프롬프트: {nprompt if nprompt else '(기본값 사용)'}")
        print(f"  - 번역 시스템 프롬프트: {tprompt if tprompt else '(기본값 사용)'}")
        
        # 기본 유효성 검사 (즉시 실패 처리용)
        if not key.strip():
            return {
                "key": key,
                "uniq": uniq,
                "callback": callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "INVALID_KEY",
                    "message": "KEY가 제공되지 않았습니다.",
                    "details": "KEY는 필수 항목입니다."
                },
                "message": "잘못된 KEY입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        if not uniq.strip():
            return {
                "key": key,
                "uniq": uniq,
                "callback": callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "INVALID_UNIQ",
                    "message": "UNIQ가 제공되지 않았습니다.",
                    "details": "UNIQ는 필수 항목입니다."
                },
                "message": "잘못된 UNIQ입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        if not callback.strip():
            return {
                "key": key,
                "uniq": uniq,
                "callback": callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "INVALID_CALLBACK",
                    "message": "콜백 URL이 제공되지 않았습니다.",
                    "details": "callback은 필수 항목입니다."
                },
                "message": "잘못된 콜백 URL입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        if not prompt.strip():
            return {
                "key": key,
                "uniq": uniq,
                "callback": callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "INVALID_PROMPT",
                    "message": "프롬프트가 제공되지 않았습니다.",
                    "details": "prompt는 필수 항목입니다."
                },
                "message": "잘못된 프롬프트입니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # 추가: uniq 값으로 진행 중인 작업을 추적하는 딕셔너리
        if uniq in active_uniq_tasks:
            existing_task = active_uniq_tasks[uniq]
            return {
                "key": key,
                "uniq": uniq,
                "callback": callback,
                "state": "error",
                "data": {
                    "translation": {
                        "original": prompt,
                        "translated": None
                    }
                },
                "error": {
                    "code": "TASK_ALREADY_RUNNING",
                    "message": f"UNIQ '{uniq}'에 해당하는 진행 중인 작업이 이미 있습니다.",
                    "details": f"진행 중인 작업 KEY: {existing_task['key']}, 시작 시간: {existing_task['start_time'].isoformat()}"
                },
                "message": "이미 진행 중인 작업이 있습니다.",
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # AsyncGenerateRequest 객체 생성 (내부 처리용)
        request = AsyncGenerateRequest(
            key=key,
            uniq=uniq,
            callback=callback,
            prompt=prompt,
            ratio=ratio,
            count=count,
            nprompt=nprompt,
            tprompt=tprompt
        )
        
        # 백그라운드 작업 시작
        print(f"🔄 백그라운드 작업 스레드 시작 (KEY: {key}, UNIQ: {uniq})")
        thread = threading.Thread(
            target=background_generate_task,
            args=(request,),
            daemon=True
        )
        thread.start()
        
        # 즉시 응답 (pending 상태)
        immediate_response = {
            "key": key,
            "uniq": uniq,
            "callback": callback,
            "state": "pending",
            "data": {
                "translation": {
                    "original": prompt,
                    "translated": None
                }
            },
            "error": None,
            "message": "요청이 접수되어 처리 대기 중입니다.",
            "processing_time_seconds": (datetime.now() - start_time).total_seconds()
        }
        
        print(f"✅ 즉시 응답 전송 완료 (KEY: {key}, UNIQ: {uniq})")
        return immediate_response
            
    except Exception as e:
        print(f"❌ 비동기 요청 처리 중 예상치 못한 오류: {e}")
        print(f"📋 오류 상세: {traceback.format_exc()}")
        
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        error_response = {
            "key": key if 'key' in locals() else 'unknown',
            "uniq": uniq if 'uniq' in locals() else '',
            "callback": callback if 'callback' in locals() else '',
            "state": "error",
            "data": {
                "translation": {
                    "original": prompt if 'prompt' in locals() else '',
                    "translated": None
                }
            },
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "서버 내부 오류가 발생했습니다.",
                "details": str(e)
            },
            "message": "서버 오류로 인해 요청을 처리할 수 없습니다.",
            "processing_time_seconds": processing_time
        }
        
        return error_response

@app.post("/cancel")
async def cancel_task(
    key: str = Form(..., description="취소할 작업의 고유 번호"),
    uniq: str = Form(..., description="회원 디비 색인번호")
):
    """진행 중인 이미지 생성 작업을 취소하는 API (POST + Form 데이터)"""
    start_time = datetime.now()
    
    try:
        print(f"🚫 작업 취소 요청 수신:")
        print(f"  - KEY: {key}")
        print(f"  - UNIQ: {uniq}")
        
        # KEY 유효성 검사
        if not key.strip():
            return {
                "status": "error",
                "success": False,
                "key": key,
                "uniq": uniq,
                "message": "KEY가 제공되지 않았습니다.",
                "error": {
                    "code": "INVALID_KEY",
                    "message": "KEY는 필수 항목입니다.",
                    "details": "취소할 작업의 KEY를 제공해주세요."
                },
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # UNIQ 유효성 검사
        if not uniq.strip():
            return {
                "status": "error",
                "success": False,
                "key": key,
                "uniq": uniq,
                "message": "UNIQ가 제공되지 않았습니다.",
                "error": {
                    "code": "INVALID_UNIQ",
                    "message": "UNIQ는 필수 항목입니다.",
                    "details": "취소할 작업의 UNIQ를 제공해주세요."
                },
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # 해당 KEY의 작업이 진행 중인지 확인
        if key not in active_tasks:
            return {
                "status": "success",
                "success": False,
                "key": key,
                "uniq": uniq,
                "message": "해당 KEY의 작업이 없습니다. (이미 완료되었거나 존재하지 않음)",
                "error": None,
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # 이미 취소된 작업인지 확인
        if active_tasks[key]["cancelled"]:
            return {
                "status": "warning",
                "success": True,
                "key": key,
                "uniq": uniq,
                "message": "이미 취소된 작업입니다.",
                "error": None,
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # 취소 플래그 설정
        active_tasks[key]["cancelled"] = True
        print(f"🚫 작업 취소 플래그 설정 완료 (KEY: {key}, UNIQ: {uniq})")
        
        # 드라이버가 있으면 강제 정리 시도
        generator = active_tasks[key].get("generator")
        if generator:
            try:
                print(f"🧹 드라이버 강제 정리 시도 (KEY: {key}, UNIQ: {uniq})")
                threading.Thread(
                    target=generator.cleanup_driver,
                    daemon=True
                ).start()
                print(f"🧹 드라이버 강제 정리 스레드 시작 (KEY: {key}, UNIQ: {uniq})")
            except Exception as cleanup_error:
                print(f"⚠️ 드라이버 강제 정리 실패 (KEY: {key}, UNIQ: {uniq}): {cleanup_error}")
        
        # active_uniq_tasks에서도 제거 (취소된 작업이므로)
        if uniq in active_uniq_tasks:
            del active_uniq_tasks[uniq]
            print(f"📋 취소로 인한 UNIQ 작업 정리 완료 (UNIQ: {uniq})")
        
        # 처리 시간 계산
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        response = {
            "status": "success",
            "success": True,
            "key": key,
            "uniq": uniq,
            "message": "작업 취소 요청이 처리되었습니다.",
            "error": None,
            "processing_time_seconds": processing_time,
            "details": {
                "cancelled_at": end_time.isoformat(),
                "task_start_time": active_tasks[key]["start_time"].isoformat() if active_tasks[key].get("start_time") else None,
                "running_time_seconds": (end_time - active_tasks[key]["start_time"]).total_seconds() if active_tasks[key].get("start_time") else 0
            }
        }
        
        print(f"✅ 작업 취소 요청 처리 완료 (KEY: {key}, UNIQ: {uniq})")
        return response
            
    except Exception as e:
        print(f"❌ 취소 요청 처리 중 예상치 못한 오류: {e}")
        print(f"📋 오류 상세: {traceback.format_exc()}")
        
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        error_response = {
            "status": "error",
            "success": False,
            "key": key if 'key' in locals() else 'unknown',
            "uniq": uniq if 'uniq' in locals() else '',
            "message": "취소 요청 처리 중 오류가 발생했습니다.",
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "서버 내부 오류가 발생했습니다.",
                "details": str(e)
            },
            "processing_time_seconds": processing_time
        }
        
        return error_response

@app.post("/test/callback")
async def test_callback(
    callback_url: str = Form(..., description="테스트할 콜백 URL"),
    key: str = Form(default="test123", description="테스트용 KEY"),
    uniq: str = Form(default="user456", description="테스트용 UNIQ"),
    state: str = Form(default="completed", description="테스트할 상태 (pending/processing/completed/error/cancelled)")
):
    """콜백 전송을 테스트하는 API"""
    start_time = datetime.now()
    
    try:
        print(f"🧪 콜백 테스트 시작:")
        print(f"  - 콜백 URL: {callback_url}")
        print(f"  - KEY: {key}")
        print(f"  - UNIQ: {uniq}")
        print(f"  - 상태: {state}")
        
        # 상태별 테스트 데이터 생성
        if state == "pending":
            test_data = {
                "key": key,
                "uniq": uniq,
                "callback": callback_url,
                "state": "pending",
                "data": {
                    "translation": {
                        "original": "테스트 프롬프트",
                        "translated": None
                    }
                },
                "error": None,
                "message": "요청이 접수되어 처리 대기 중입니다.",
                "processing_time_seconds": 0.002
            }
        elif state == "processing":
            test_data = {
                "key": key,
                "uniq": uniq,
                "callback": callback_url,
                "state": "processing",
                "data": {
                    "translation": {
                        "original": "테스트 프롬프트",
                        "translated": None
                    }
                },
                "error": None,
                "message": "이미지 생성이 진행 중입니다.",
                "processing_time_seconds": 2.5
            }
        elif state == "completed":
            test_data = {
                "key": key,
                "uniq": uniq,
                "callback": callback_url,
                "state": "completed",
                "data": {
                    "images": [
                        "https://coresolution1.smilecast.co.kr/images/dipseek/test1.jpg",
                        "https://coresolution1.smilecast.co.kr/images/dipseek/test2.jpg"
                    ],
                    "translation": {
                        "original": "테스트 프롬프트",
                        "translated": "test prompt"
                    },
                    "metadata": {
                        "prompt": "테스트 프롬프트",
                        "shape": "portrait",
                        "ratio": 1,
                        "requested_count": 2,
                        "generated_count": 2,
                        "timestamp": start_time.isoformat()
                    }
                },
                "error": None,
                "message": "이미지 생성이 성공적으로 완료되었습니다.",
                "processing_time_seconds": 15.23
            }
        elif state == "error":
            test_data = {
                "key": key,
                "uniq": uniq,
                "callback": callback_url,
                "state": "error",
                "data": {
                    "translation": {
                        "original": "테스트 프롬프트",
                        "translated": None
                    }
                },
                "error": {
                    "code": "GENERATION_FAILED",
                    "message": "테스트용 실패 메시지입니다.",
                    "details": "이것은 콜백 테스트용 오류입니다."
                },
                "message": "이미지 생성이 실패했습니다.",
                "processing_time_seconds": 8.45
            }
        elif state == "cancelled":
            test_data = {
                "key": key,
                "uniq": uniq,
                "callback": callback_url,
                "state": "cancelled",
                "data": {
                    "translation": {
                        "original": "테스트 프롬프트",
                        "translated": None
                    }
                },
                "error": {
                    "code": "TASK_CANCELLED",
                    "message": "사용자 요청으로 작업이 취소되었습니다.",
                    "details": "작업이 중간에 취소되었습니다."
                },
                "message": "작업이 취소되었습니다.",
                "processing_time_seconds": 5.12
            }
        else:
            return {
                "status": "error",
                "success": False,
                "message": "지원하지 않는 상태입니다.",
                "error": {
                    "code": "INVALID_STATE",
                    "message": f"상태 '{state}'는 지원하지 않습니다.",
                    "details": "사용 가능한 상태: pending, processing, completed, error, cancelled"
                },
                "processing_time_seconds": (datetime.now() - start_time).total_seconds()
            }
        
        # 콜백 전송 시도
        print(f"📞 테스트 콜백 전송 중...")
        send_callback(callback_url, test_data)
        
        # 처리 시간 계산
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        response = {
            "status": "success",
            "success": True,
            "message": "콜백 테스트가 완료되었습니다.",
            "data": {
                "test_callback_url": callback_url,
                "test_key": key,
                "test_uniq": uniq,
                "test_state": state,
                "sent_data": test_data
            },
            "error": None,
            "processing_time_seconds": processing_time
        }
        
        print(f"✅ 콜백 테스트 완료")
        return response
        
    except Exception as e:
        print(f"❌ 콜백 테스트 중 오류: {e}")
        print(f"📋 오류 상세: {traceback.format_exc()}")
        
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        error_response = {
            "status": "error",
            "success": False,
            "message": "콜백 테스트 중 오류가 발생했습니다.",
            "error": {
                "code": "TEST_ERROR",
                "message": str(e),
                "details": "콜백 테스트 실행 중 예외 발생"
            },
            "processing_time_seconds": processing_time
        }
        
        return error_response

@app.post("/test/receive_callback")
async def receive_callback_test(
    key: str = Form(..., description="전달받은 KEY"),
    uniq: str = Form(..., description="전달받은 UNIQ"),
    json: str = Form(..., description="전달받은 JSON 데이터")
):
    """콜백을 받아서 확인하는 테스트 엔드포인트 (POST + Form 데이터)"""
    start_time = datetime.now()
    
    try:
        print(f"\n🎯 콜백 수신 테스트:")
        print(f"  📨 수신 시간: {start_time.isoformat()}")
        print(f"  🔑 KEY: {key}")
        print(f"  👤 UNIQ: {uniq}")
        print(f"  📦 JSON 길이: {len(json)} 문자")
        print(f"  📋 Raw JSON: {json[:200]}{'...' if len(json) > 200 else ''}")
        
        # JSON 파싱 시도
        try:
            import json as json_module
            parsed_data = json_module.loads(json)
            print(f"  ✅ JSON 파싱 성공:")
            print(f"    - State: {parsed_data.get('state', 'N/A')}")
            print(f"    - Message: {parsed_data.get('message', 'N/A')}")
            print(f"    - Error: {parsed_data.get('error', 'N/A')}")
            
            # 상태별 추가 정보 출력
            if parsed_data.get('state') == 'completed':
                images = parsed_data.get('data', {}).get('images', [])
                print(f"    - 이미지 개수: {len(images)}개")
                for i, img in enumerate(images, 1):
                    print(f"      {i}. {img}")
            elif parsed_data.get('state') == 'error':
                error_info = parsed_data.get('error', {})
                print(f"    - 오류 코드: {error_info.get('code', 'N/A')}")
                print(f"    - 오류 상세: {error_info.get('details', 'N/A')}")
                
        except Exception as parse_error:
            print(f"  ❌ JSON 파싱 실패: {parse_error}")
            parsed_data = None
        
        # 처리 시간 계산
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        response = {
            "status": "success",
            "success": True,
            "message": "콜백을 성공적으로 수신했습니다.",
            "data": {
                "received_at": start_time.isoformat(),
                "received_key": key,
                "received_uniq": uniq,
                "json_length": len(json),
                "parsed_successfully": parsed_data is not None,
                "parsed_data": parsed_data if parsed_data else None,
                "raw_json_preview": json[:500] + "..." if len(json) > 500 else json
            },
            "error": None,
            "processing_time_seconds": processing_time
        }
        
        print(f"  🎉 콜백 수신 처리 완료 ({processing_time:.3f}초)\n")
        return response
        
    except Exception as e:
        print(f"  ❌ 콜백 수신 처리 중 오류: {e}")
        print(f"  📋 오류 상세: {traceback.format_exc()}")
        
        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds()
        
        error_response = {
            "status": "error",
            "success": False,
            "message": "콜백 수신 처리 중 오류가 발생했습니다.",
            "data": {
                "received_at": start_time.isoformat(),
                "received_key": key if 'key' in locals() else 'unknown',
                "received_uniq": uniq if 'uniq' in locals() else 'unknown',
                "json_length": len(json) if 'json' in locals() else 0
            },
            "error": {
                "code": "CALLBACK_RECEIVE_ERROR",
                "message": str(e),
                "details": "콜백 수신 엔드포인트 처리 중 예외 발생"
            },
            "processing_time_seconds": processing_time
        }
        
        return error_response

@app.get("/debug/active_tasks")
async def get_active_tasks():
    """현재 진행 중인 작업 상태를 확인하는 디버깅 엔드포인트"""
    try:
        current_time = datetime.now()
        
        # active_tasks 상태 정리
        active_tasks_info = {}
        for key, task_info in active_tasks.items():
            start_time = task_info.get("start_time")
            running_time = (current_time - start_time).total_seconds() if start_time else 0
            
            active_tasks_info[key] = {
                "status": task_info.get("status", "unknown"),
                "cancelled": task_info.get("cancelled", False),
                "uniq": task_info.get("uniq", "unknown"),
                "start_time": start_time.isoformat() if start_time else None,
                "running_time_seconds": running_time,
                "prompt": task_info.get("prompt", "unknown")[:100] + "..." if len(task_info.get("prompt", "")) > 100 else task_info.get("prompt", "unknown"),
                "callback": task_info.get("callback", "unknown"),
                "callback_sent": task_info.get("callback_sent", False)
            }
        
        # active_uniq_tasks 상태 정리
        active_uniq_info = {}
        for uniq, uniq_info in active_uniq_tasks.items():
            start_time = uniq_info.get("start_time")
            running_time = (current_time - start_time).total_seconds() if start_time else 0
            
            active_uniq_info[uniq] = {
                "key": uniq_info.get("key", "unknown"),
                "status": uniq_info.get("status", "unknown"),
                "start_time": start_time.isoformat() if start_time else None,
                "running_time_seconds": running_time
            }
        
        return {
            "status": "success",
            "timestamp": current_time.isoformat(),
            "data": {
                "active_tasks_count": len(active_tasks),
                "active_uniq_count": len(active_uniq_tasks),
                "active_tasks": active_tasks_info,
                "active_uniq_tasks": active_uniq_info
            },
            "message": "현재 진행 중인 작업 상태 조회 완료"
        }
        
    except Exception as e:
        return {
            "status": "error",
            "timestamp": datetime.now().isoformat(),
            "error": {
                "code": "DEBUG_ERROR",
                "message": str(e),
                "details": "디버깅 정보 조회 중 오류 발생"
            },
            "message": "디버깅 정보 조회 실패"
        }

if __name__ == "__main__":
    import warnings
    import logging
    import os
    import sys
    
    # Python 로그도 억제
    logging.getLogger().setLevel(logging.WARNING)
    
    # 불필요한 경고 메시지 억제
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    warnings.filterwarnings("ignore", category=FutureWarning)
    warnings.filterwarnings("ignore", category=UserWarning)
    
    # Chrome 관련 로그 억제
    os.environ["PYTHONHTTPSVERIFY"] = "0"
    os.environ["PYTHONWARNINGS"] = "ignore:Unverified HTTPS request"
    os.environ["CHROME_LOG_FILE"] = "NUL"  # Windows에서 Chrome 로그 비활성화
    
    # 로그 레벨 설정
    logging.getLogger("uvicorn").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.error").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
    logging.getLogger("selenium").setLevel(logging.WARNING)
    logging.getLogger("undetected_chromedriver").setLevel(logging.WARNING)
    
    # 표준 에러 출력을 null로 리다이렉트 (Chrome 에러 메시지 억제)
    if sys.platform == "win32":
        os.environ["CHROME_LOG_FILE"] = "NUL"
        import subprocess
        DEVNULL = subprocess.DEVNULL
    else:
        DEVNULL = open(os.devnull, 'w')
    
    print("🚀 VM Character Generator API (SEC) 시작...")
    print("📍 포트: 64091")
    
    uvicorn.run(
        app, 
        host="0.0.0.0", 
        port=64091, 
        log_level="error",
        access_log=False
    )