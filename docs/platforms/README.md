# 플랫폼 API 정리

치지직과 숲의 내부(비공식) API를 찾아 적은 것이다. platforms 라이브러리(`src/konuri_platforms/`)가 이 문서를 보고 만든다(ADR-0003, ADR-0004).

| 문서 | 내용 |
|---|---|
| [chzzk.md](chzzk.md) | 치지직: 도메인별 엔드포인트, 파라미터, 응답 모양, 로그인, 넘기는 법 |
| [soop.md](soop.md) | 숲: 같은 것. `rowKey`를 얻는 법 |
| [names.md](names.md) | 이름이 겹치거나 갈리는 필드의 표와, 라이브러리가 쓸 통일된 이름 |
| 이 문서 | 찾은 방법과 도구, 다시 녹화하는 법, 녹화 응답, 이용약관, 확인하지 못한 것 |

2026-12-08에 **로그인 없이** 확인했다. 내부 API는 예고 없이 바뀐다. 문서와 다르게 움직이면 아래 "다시 녹화하는 법"대로 다시 찾는다.

## 찾은 방법

1. 브라우저를 자동으로 몰아 두 사이트를 돌면서 요청을 HAR로 녹화했다: 홈, 채널, 다시보기 목록, 다시보기 재생(광고를 넘기고 중간으로 건너뛰기까지), 클립, 검색, 라이브.
2. HAR에서 API 요청만 추렸다(치지직 2,906개 중 80여 가지, 숲 2,031개 중 60여 가지).
3. konuri가 쓸 엔드포인트는 `curl`로 직접 불러 봤다: 파라미터를 빼거나 바꿔 보고, 끝까지 넘겨 보고, 없는 원고·옛 원고·성인 원고를 넣어 봤다.

문서에서 "확인했다"는 3까지 한 것이고, "녹화에서 봤다"는 2까지만 한 것이다.

### 놓친 것을 찾는 법

녹화는 **눌러 본 것만** 담는다. 처음에는 클립이 나온 다시보기와 초를 "응답에 없다"고 적었는데, 주인이 "원본 영상 보기 버튼이 그 초로 간다"고 알려 줘서 찾았다. 화면이 하는 일은 어딘가의 응답이나 코드에 반드시 있다. 그래서 "없다"고 적기 전에 아래 넷을 훑는다. 다시 찾을 때도 같다.

| 훑기 | 하는 법 | 이것으로 찾은 것 |
|---|---|---|
| 1. 웹 코드 | 녹화에 담긴 `.js`(본문이 빠진 것은 주소로 다시 받는다)에서 API 경로와 값의 목록을 뽑아 문서와 견준다. 치지직은 `` .get(`/videos/${…}`) `` 꼴, 숲은 `concat(…,"/station/video/a/…")` 꼴이다 | 숲 자막 요청(`/subtitle/vod`), `originalVodInfo`, 치지직 `sortType`·`videoType`·`userAdultStatus`·`messageStatusType`의 값 목록, 숲 `file_type`·`adult_status`·`orderBy`의 값 목록 |
| 2. 응답의 필드 | 녹화 응답의 모든 키를 꺼내 문서에 이름이 없는 것을 본다 | 숲 `is_subtitle`·`subtitle_lang`·`clip_seek_time`·`catch_story_idx`, 치지직 `aiCaptionActive`·`membershipBenefitType`·`watchTimeline` |
| 3. 화면의 버튼 | 화면마다 누를 수 있는 것의 이름을 모두 뽑고, 하나씩 "이것의 자료는 어느 응답인가"를 댄다. 대지 못하면 눌러서 가는 주소와 나가는 요청을 본다 | 숲 "Full 영상"(클립 → 다시보기의 초), "CC"(자막), "스토리"(캐치 묶음). 치지직 "원본 영상 보기"는 주인이 알려 줬다 |
| 4. 값이 하나뿐인 필드 | "다른 값은 보지 못했다"고 적은 필드마다 다른 종류의 표본을 일부러 찾는다: 목록의 종류를 바꿔 가며 여러 영상을 부르고, 채팅을 수십 쪽 넘기며 값을 센다 | 치지직 `CBOTBLIND`(가려진 채팅), 숲 `show_chat: "N"`과 `file_type`의 다른 값, 치지직 `aiCaptionActive: true`(EWC 다시보기의 자막. 웹 코드의 안내 글에서 EWC를 보고 그 채널을 찾았다) |

4의 `CBOTBLIND`는 이미 커밋한 녹화 응답에도 들어 있었는데 문서에는 "보지 못했다"고 적혀 있었다. 받은 자료를 세어 보지 않고 앞의 몇 개만 보고 적은 탓이다.

## 도구

이슈 #4의 후보 셋을 모두 돌려 보고 정했다. 녹화는 agent-browser로 하고, 나머지 둘은 커밋되는 것을 만드는 데 쓰지 않았다.

| 도구 | 돌려 본 결과 |
|---|---|
| agent-browser 0.45.0(`network har`, `derive-client` 스킬의 절차) | **쓴다.** 아래 |
| `har-to-openapi --multi-spec` 3.0.1 | **훑어볼 때만 쓴다.** 아래 |
| Chrome DevTools MCP(`chrome-devtools-mcp` 1.15.0) | **녹화에는 쓰지 않는다.** 요청 하나를 자세히 볼 때는 쓸 만하다. 아래 |
| `curl` + `jq` | 확인에 썼다. 녹화가 아니라 "이 파라미터를 빼면?"을 물을 때 |

agent-browser를 고른 이유:

- **HAR이 남는다.** 완료 조건이 "지운 HAR을 커밋한다"여서 HAR을 내보내는 도구여야 한다. 응답 본문(JSON, XML)이 HAR에 같이 담긴다.
- **깔 것이 적다.** `npm install -g agent-browser` 하나면 되고, 이미 깔린 Chrome을 새 프로필로 띄워 쓴다(브라우저를 따로 내려받지 않았다). 새 프로필이라 주인의 로그인 쿠키가 녹화에 섞이지 않는다.
- **명령줄이라 다시 돌릴 수 있다.** 아래 명령을 그대로 다시 치면 된다.

써 보고 안 것:

- 화면을 빨리 넘기면 **응답 본문이 빠진다**(상태와 주소만 남는다). 치지직 55개 중 14개, 숲 24개(추천 목록을 빼기 전) 중 6개가 그랬다. 화면마다 몇 초 기다리고, 빠진 것은 `curl`로 채운다.
- **웹소켓은 HAR에 담기지 않는다.** 라이브 채팅은 이 방법으로 못 본다.
- 다시보기는 재생을 눌러야 채팅 요청이 나간다. 앞 광고가 재생 버튼을 덮고 있어서 광고의 SKIP을 먼저 눌러야 한다.
- HAR 하나가 수십 MB다(치지직 78MB). 쿠키와 서명된 주소가 그대로 들어 있다.

`har-to-openapi --multi-spec`을 돌려 보고 안 것(원본 HAR 두 개에 `--attempt-to-parameterize-url --examples none`으로):

- 1초쯤에 도메인마다 OpenAPI 파일을 하나씩 만든다: 치지직 2,906개 요청에서 42개 파일에 821가지, 숲 2,031개에서 48개 파일에 493가지. 쿼리 파라미터, 폼 본문(`nTitleNo` 등), JSON 응답의 필드와 타입이 자동으로 적힌다. **무엇이 있는지 처음 훑기에 좋다.**
- 주소에서 숫자만 `{id}`로 묶는다. 치지직 채널 아이디(32자리 16진수)와 숲 스트리머 아이디는 그대로 남아 채널마다 다른 경로가 되고, 치지직의 암호화된 `/service/t/…` 주소는 요청마다 경로가 된다.
- 광고, 통계, 정적 파일 도메인도 파일이 된다. `--include-domains`로 골라야 한다.
- XML 응답(숲 채팅)과 글자열 안의 JSON(치지직 `profile`, `extras`)은 `string`으로만 나온다.
- 넘기다 끝나면 어떻게 되는지, 없는 원고에 무엇이 오는지, 필드의 단위와 뜻은 나오지 않는다. 문서에 필요한 것은 이쪽이라 직접 불러서 확인했다.
- 본문이 빠진 요청은 그대로 빠진다(치지직 932개, 숲 453개가 `body-missing`). HAR을 만드는 도구가 아니라 HAR을 읽는 도구라 agent-browser를 대신하지 못한다.
- 만든 파일에는 주소에 든 아이디와 암호화된 값이 그대로 남아서 커밋하지 않았다.

Chrome DevTools MCP를 돌려 보고 안 것(`--isolated --headless`로 띄워 치지직 다시보기 화면 하나를 열고 `list_network_requests`, `get_network_request`를 불렀다):

- 이것도 이미 깔린 Chrome을 새 프로필로 띄운다. `list_network_requests`가 요청을 종류(`xhr`, `fetch`)로 걸러 주고, `get_network_request`가 요청 하나의 헤더와 **응답 본문**을 준다(원고 정보 요청 하나로 확인했다. 화면을 빨리 넘길 때 agent-browser처럼 본문이 빠지는지는 보지 않았다).
- **HAR로 내보내는 도구가 없다.** 요청을 하나씩 번호로 꺼내야 하고, 본문은 최근 화면 이동 3번(`--maxNavigationSaved`, 25까지)의 것만 남는다. 지운 HAR을 커밋해야 하는 이 일에는 맞지 않는다.
- MCP 서버라 MCP 클라이언트(에이전트)가 있어야 돈다. 명령 몇 줄로 다시 돌릴 수 없다.
- 기본값으로 사용 통계를 Google에 보낸다. `--no-usage-statistics`로 껐다.
- 다시 찾을 때 "이 요청의 본문이 뭐였지?"를 볼 때는 `curl`로 다시 부르는 것보다 이쪽이 낫다(브라우저가 실제로 보낸 헤더가 같이 보인다).

## 다시 녹화하는 법

원본 HAR은 레포 밖에 둔다(아래에서는 `~/konuri-har/`). 커밋하지 않는다.

```bash
npm install -g agent-browser
export AGENT_BROWSER_SESSION=konuri
export AGENT_BROWSER_USER_AGENT='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36'

agent-browser open about:blank
agent-browser network har start
agent-browser open https://chzzk.naver.com/video/<번호>   # 화면마다 열고
agent-browser wait 8000                                    # 기다리고
agent-browser snapshot -i -c                               # 누를 것을 찾아(광고 SKIP, 재생)
agent-browser click @e129                                  # 누른다
agent-browser eval '(()=>{document.querySelector("video").currentTime=3600})()'   # 건너뛰기
agent-browser network har stop ~/konuri-har/chzzk.har
agent-browser close
```

지워서 레포에 넣기:

```bash
# HAR: 남길 주소의 정규식, 버릴 주소의 정규식(시청자 글이 든 것, 통계, 광고)
uv run python -m konuri_platforms.har har --keep tests/platforms/streamers.txt ~/konuri-har/chzzk.har tests/platforms/chzzk/session.har \
  '^https://(api\.chzzk\.naver\.com|comm-api\.game\.naver\.com|routing\.chat\.naver\.com|apis\.naver\.com/(nng_main|policy))' \
  '/chats\?|/comments|mcollector|getUserStatus|donation|log-power|/service/t/|watch-event|cheat-key|offerwall|paid-product|badges|banners|skins|access-token'
uv run python -m konuri_platforms.har har --keep tests/platforms/streamers.txt ~/konuri-har/soop.har tests/platforms/soop/session.har \
  '^https://(api-channel|api-live|api\.m|chapi|stbbs|st|live|sch|vod|item\.m)\.sooplive\.com/(api|v1|station)' \
  'ChatLoadSplit|bbs_memo|set_.*log|da_block|emoticon|ad-info|myplus|starballoon|gift|eventpopup|banner|editangle|get_private_info|get_vod_list'

# 녹화 응답: curl로 받은 파일들을 한 번에(같은 시청자가 같은 가짜 이름을 받도록)
uv run python -m konuri_platforms.har responses --keep tests/platforms/streamers.txt tests/platforms/chzzk ~/konuri-har/chzzk/*.json
uv run python -m konuri_platforms.har responses --keep tests/platforms/streamers.txt tests/platforms/soop ~/konuri-har/soop/*
```

`tests/platforms/streamers.txt`에는 남겨도 되는 사람(녹화한 채널의 스트리머)의 아이디와 닉네임을 한 줄에 하나씩 적는다. 다른 채널을 녹화하면 그 스트리머를 여기에 더한다. 적지 않은 사람은 모두 가짜로 바뀐다.

숲의 `get_vod_list.php`(플레이어 옆 추천 목록)는 HAR에서 뺐다. 시청자가 만든 캐치가 섞여 있고, 만든 사람이 아이디 말고도 방송국 번호와 주소 글자열로 여러 군데 들어 있다.

손으로 바꾼 것: `view-clip.json`과 `view-no-chat.json`은 시청자가 만든 클립과 올린 영상이라 `station_no`와 `bbs_no`가 그 시청자의 방송국 번호다. 숫자라 스크립트가 누구 것인지 가릴 수 없어서 `1`로 바꿨다(`station_logo`의 주소도 손으로 맞췄다). 원고 번호(`title_no`)는 요청에 쓰는 값이라 남겼다. 2026-12-10에 받은 숲 `clip-views/`와 `clips-*.json`도 같다: `station_no`·`bbs_no`·`stationNo`·`bbsNo`는 `1`로, `station_logo`는 가짜 아이디의 주소로 바꿨다. `clip-card.json`에서는 `vod`, `reportUrl`, `mobileEndUrl`을 뺐다.

## 지우기와 검사

`src/konuri_platforms/har.py`가 한다.

| 하는 일 | 내용 |
|---|---|
| 비밀 값과 접속에 묶인 값 지우기(`scrub`) | 쿠키(요청·응답의 `cookies`, `Cookie`·`Set-Cookie` 헤더), 인증 헤더, 이름에 `token`·`auth`·`secret`·`key`·`session`·`ticket` 등이 든 헤더·쿼리·JSON 키의 값, 서명된 주소의 서명(`hdnts`, `__gda__`, `_lsu_sa_`), JWT, `Bearer` 값, 메일 주소를 `REDACTED`로 바꾼다(값이 목록이어도 바꾼다: 치지직 `liveTokenList`). 비밀은 아니어도 **녹화한 브라우저나 그때의 접속에 묶였을 수 있는 값**도 같이 바꾼다: 치지직 `deviceId`·`device_id`, `apigw-uuid`, `dt`, `recId`, `contentLineage`, `session.id`, 숲 `colony_content`, `unique_path_key`, `campaign_flow_id`(요청마다 달라지고 무엇으로 만드는지 모른다. 라이브러리 테스트에는 쓰이지 않는다). 이름은 남긴다(어느 요청이 쿠키를 보냈는지 보려고). 글자열 안에 든 JSON(응답 본문, 채팅의 `extras`)도 들어가서 본다 |
| 줄이기(`slim`) | 남길 주소만, JSON·XML 응답만, 엔드포인트마다 둘까지, JSON 목록은 앞의 셋까지 |
| 시청자 가리기(`pseudonymize`) | **녹화 응답과 HAR 양쪽에서** 사람을 가리키는 키(치지직 `userIdHash`·`nickname`·`profileImageUrl`·`editorId`·`editorName`, 숲 `userId`·`user_id`·`bj_id`·`writer_id`·`…_nick`·`profileImage`, 숲 채팅 XML의 `<u>`·`<n>`, 주소 안의 `user_id=…`)의 값을 가짜(`viewer7`, `시청자8`)로 바꾸고 프로필 그림 주소는 비운다. 같은 사람은 같은 가짜를 받는다. `--keep`에 적힌 스트리머만 남는다(숲은 스트리머와 시청자가 같은 키를 써서 이름으로 가른다) |
| 검사(`leaks`, `viewers_left`) | `scrub`이나 `pseudonymize`가 바꿀 곳이 하나라도 남아 있으면 돌려준다 |

`tests/test_platforms_har.py`가 `tests/platforms/` 아래의 모든 파일에 `leaks`와 `viewers_left`를 돌린다. 쿠키, 토큰, 인증 헤더, 접속에 묶인 값, 가짜로 바뀌지 않은 시청자가 남은 파일을 넣으면 CI의 `test`가 떨어진다.

검사가 보는 것은 위에 적은 키뿐이다. 새 엔드포인트를 녹화하면 사람이 다른 키나 숫자(방송국 번호)로 들어 있을 수 있으니, 원본에서 사람 값을 모아 커밋할 파일에 남았는지 한 번 견줘 본다(이번에 그렇게 해서 캐치를 만든 사람이 주소 글자열에 남은 것을 찾았다).

시청자를 가리는 것은 이슈가 요구한 것은 아니다. 공개 레포에 남의 아이디와 닉네임을 올리지 않으려고 했다(숲 약관 제12조가 다른 이용자의 개인정보 수집·저장을 다룬다). 열혈팬과 구독 순위, 방송국 게시판에 글을 쓴 사람, 클립과 캐치를 만든 사람, 추천 목록에 나온 다른 스트리머도 가짜로 바뀐다. 채팅과 게시글의 **내용**은 그대로다. 내용 안에 누가 다른 사람의 닉네임을 적었다면 그것은 남아 있다.

## 녹화 응답

라이브러리 이슈(#5, #6)의 테스트가 네트워크 없이 쓰는 것이다. 모두 2026-12-08에 로그인 없이 받았다. HTTP 상태는 파일에 없으니 여기 적는다.

### `tests/platforms/chzzk/`

| 파일 | 요청 | HTTP | 무엇 |
|---|---|---|---|
| `video.json` | `GET /service/v3/videos/16549826` | 200 | 원고 정보(4시간 30분) |
| `video-no-chat.json` | `GET /service/v3/videos/1698` | 200 | 채팅이 없는 옛 원고(2023-12-19) |
| `video-adult-logged-out.json` | `GET /service/v3/videos/16552825` | 200 | 성인 원고, 로그인 없이 |
| `video-missing.json` | `GET /service/v3/videos/999999999` | 404 | 없는 원고 |
| `chats-0.json` | `GET /service/v1/videos/16549826/chats?playerMessageTime=0` | 200 | 채팅 첫 쪽(200개) |
| `chats-1.json` | `…?playerMessageTime=517245`(첫 쪽의 `nextPlayerMessageTime`) | 200 | 이어지는 둘째 쪽 |
| `chats-last.json` | `…?playerMessageTime=16190000` | 200 | 마지막 쪽(`nextPlayerMessageTime: null`) |
| `chats-no-chat.json` | `GET /service/v1/videos/1698/chats?playerMessageTime=0` | 200 | 채팅이 없는 원고의 빈 응답 |
| `chats-out-of-range.json` | `…/16549826/chats?playerMessageTime=99999999` | 400 | 원고 길이를 넘긴 시각 |
| `channel.json` | `GET /service/v1/channels/8a59b34b46271960c1bf172bb0fac758` | 200 | 채널 정보 |
| `videos.json` | `GET /service/v1/channels/…/videos?sortType=LATEST&pagingType=PAGE&page=0&size=5` | 200 | 다시보기 목록 한 쪽 |
| `clip-card.json` | `GET creatorhub-api.naver.com/api/v9.0/clipviewer/card?serviceType=CHZZK&seedMediaId={videoId}`(클립 `gY6rr1queB`) | 200 | 클립 카드. 클립이 나온 다시보기와 초(`extraLinks`). 만든 사람은 가짜로 바꾸고 `vod`, `reportUrl`, `mobileEndUrl`은 뺐다 |
| `clips-recent.json` | `GET /service/v1/channels/{channelId}/clips?filterType=ALL&orderType=RECENT&size=50` | 200 | 채널의 클립 최신순 50개(2026-12-10 받음, 아래도 같다) |
| `clips-recent-3.json`, `clips-recent-3-next.json` | 같은 요청에 `size=3`, 다음 쪽은 `&clipUID=wLDLCMZghI`(첫 쪽의 `page.next`) | 200 | 넘기기 |
| `clips-popular.json` | 같은 요청에 `orderType=POPULAR&size=3` | 200 | 인기순 |
| `clip-cards/{clipUID}.json` | 클립 카드(위 `clip-card.json`과 같은 요청), 클립 17개 | 200 | `clips-recent.json`의 앞 14개와 인기순 3개. 라이브로 가는 카드(`Twvl9EcunP`), `TEXT` 링크가 아예 없는 카드(`bqMgzivPq5`, `wLDLCMZghI`)가 섞여 있다. `clip-card.json`처럼 만든 사람을 가짜로 바꾸고 `vod`, `reportUrl`, `mobileEndUrl`을 뺐다 |
| `video-16581620.json` | `GET /service/v3/videos/16581620` | 200 | 위 클립들이 나온 다시보기(2026-12-09 11:42:51 시작) |
| `chats-clip.json` | `GET /service/v1/videos/16581620/chats?playerMessageTime=505000` | 200 | 클립 `8SSq03GeBc`(505초부터 60초) 구간의 채팅. 받은 200개 중 **앞의 30개만** 남겼다(클립 끝을 넘는 채팅이 보이면 멈추는 데 충분하다) |
| `playback.json` | `GET play.vod.naver.com/v3/playback/{videoId}?key={inKey}`(다시보기 16549826, JSON) | 200 | 재생 목록. 소리와 영상(`video/mp4`) `AdaptationSet`만 남기고 `inKey`와 서명 값(`_lsu_sa_`)은 `REDACTED`, `Representation`은 둘(64kbps는 시험용으로 더했다)로 줄였다 |
| `subtitle-ko.vtt` | 원고 14849725의 재생 정보(`play.vod.naver.com/v3/playback/{videoId}?key={inKey}`) 속 `nvod:Subtitle lang="ko-KR"`의 주소 | 200 | 자막 파일(WebVTT)의 앞 41줄. 영어 중계를 번역한 한국어 자막이다 |
| `session.har` | 브라우저 녹화 | | 지우고 줄인 HAR(요청 55개). 채팅과 댓글은 뺐다 |

### `tests/platforms/soop/`

| 파일 | 요청 | HTTP | 무엇 |
|---|---|---|---|
| `view.json` | `POST api.m.sooplive.com/station/video/a/view`(`nTitleNo=214664709&nApiLevel=11&nPlaylistIdx=0`) | 200 | 원고 정보(10시간 51분, 파일 5개) |
| `view-adult-logged-out.json` | 같은 요청, `nTitleNo=214625573` | 200 | 성인 원고, 로그인 없이 |
| `view-missing.json` | 같은 요청, `nTitleNo=999999999` | 200 | 없는 원고(`result: -1`) |
| `view-no-chat.json` | 같은 요청, `nTitleNo=210583739` | 200 | 채팅이 없는 영상(올린 영상, `show_chat: "N"`, `files[].chat` 없음). 올린 사람은 가짜로 바꿨다 |
| `subtitle-2-3600.json` | `GET translate-api.sooplive.com/subtitle/vod/214664709?lang=ko_KR&fileInfoKey=20261207_B5AFADFC_299133795_2&startTime=3600` | 200 | 파일 2의 자막(받아쓴 말) 3,600~5,400초, 214줄 |
| `view-clip.json` | 같은 요청, `nTitleNo=214373437` | 200 | 클립. 클립이 나온 다시보기와 초(`original_vod`, `clip_seek_time`). 만든 시청자는 가짜로 바꿨다 |
| `clips-recent.json` | `GET api-channel.sooplive.com/v1.3/channel/ioioiobb/vod/clip?…&orderBy=reg_date&perPage=20&page=1`(2026-12-10 받음, 아래도 같다) | 200 | 채널의 클립 최신순 20개 |
| `clips-popular.json` | 같은 요청에 `orderBy=read_cnt` | 200 | 인기순(조회수) 20개 |
| `clip-views/{title_no}.json` | 원고 정보(`view`)와 같은 요청, 클립 12개 | 200 | 최신순 앞 10개(214664709 방송 시작 전 클립의 앞까지)와 인기순 2개. `original_vod`가 `null`인 것(214909871), 채팅이 `ChatLoadSplit.php` 꼴인 클립(214737583)이 섞여 있다 |
| `clip-chat.xml` | 클립 214640645의 `files[0].chat`(`vod-normal-kr-cdn-z01.sooplive.com/clip/…_c.xml?type=clip`) | 200 | 클립이 갖고 있는 채팅. `t`는 클립 처음부터 센 초(0.26~121.7초, 길이 126초) |
| `chat-1-0.xml` | `GET videoimg.sooplive.com/php/ChatLoadSplit.php?rowKey=20261207_68A80B8E_299133795_1_c&startTime=0` | 200 | 파일 1(72초)의 채팅 |
| `chat-2-0.xml` | `…?rowKey=20261207_B5AFADFC_299133795_2_c&startTime=0` | 200 | 파일 2의 0~300초 |
| `chat-2-300.xml` | `…&startTime=300` | 200 | 파일 2의 300~600초 |
| (파일 없음) | `…&startTime=18000` | 404 | 채팅이 없는 구간. 본문이 비어 있어 파일로 두지 않았다 |
| `station.json` | `GET api-channel.sooplive.com/v1.1/channel/ioioiobb/station` | 200 | 채널 정보 |
| `vods-review.json` | `GET api-channel.sooplive.com/v1.3/channel/ioioiobb/vod/review?…&perPage=20&page=1&…` | 200 | 다시보기 목록 한 쪽 |
| `session.har` | 브라우저 녹화 | | 지우고 줄인 HAR(요청 22개). 채팅, 댓글, 추천 목록은 뺐다 |

녹화 응답은 받은 그대로에서 비밀 값과 시청자 이름만 바꾼 것이다. JSON은 다시 써서 공백이 원본과 다르다. `inKey`와 `extraToken` 자리에는 `REDACTED`가 들어 있다.

## 이용약관

ADR-0003이 열어 둔 것이다: 두 플랫폼 약관에서 자동 수집과 내려받기를 다루는 조항. 2026-12-08에 원문을 읽었다(아래 표의 것은 모두 원문 대조). 법률 판단이 아니라 어디에 무엇이 있는지의 정리다.

요약:

- **자동 수집을 명시해서 금지하는 글은 네이버 쪽에 있다.** 숲 약관에는 크롤링·자동화라는 말이 없고, "서비스에서 얻은 정보를 승낙 없이 이용 목적 밖으로 복제"와 "다른 이용자의 개인정보 수집·저장"을 금지한다.
- **두 플랫폼 모두 공식 Open API가 따로 있지만 다시보기와 지난 채팅은 주지 않는다.** konuri가 쓰는 엔드포인트는 그 밖의 것이다.
- konuri는 편집자가 자기 컴퓨터에서 원고 하나씩 가져오는 도구다(ADR-0002). 그래도 약관상 허락된 방법은 아니다. ADR-0003대로, 남에게 서비스로 열기 전에 다시 정한다.

### 치지직(네이버)

치지직만의 시청자용 이용약관은 찾지 못했다. 치지직 화면 아래쪽은 네이버 이용약관과 네이버 게임 커뮤니티 가이드로 이어진다.

| 문서 | 어디 | 요점 |
|---|---|---|
| [책임의 한계와 법적고지](https://policy.naver.com/policy/disclaimer.html) | "서비스 접근 및 이용 관련 안내" 단락(조 번호 없음) | 매크로, 봇, 크롤러, 스크래퍼 같은 자동화된 방식으로 네이버 서비스나 네이버의 API 서버에 접속하거나 정보를 모으는 것을 금지한다. 예외는 셋: 네이버가 미리 허락한 경우, 공식 API를 클라이언트 아이디를 받아 약관대로 쓰는 경우, 개발자 가이드와 robots.txt가 허용한 범위의 접근. 그 밖은 정보통신망법 위반이 될 수 있고 차단과 법적 조치를 할 수 있다고 적혀 있다 |
| [네이버 이용약관](https://policy.naver.com/rules/service.html)(시행 2026-10-01) | "네이버 서비스 이용과 관련하여 몇 가지 주의사항이 있습니다" | 사전 허락 없이 자동화된 수단으로 가입, 로그인, 게시하거나 서비스에 올라온 회원 아이디와 게시물을 수집하는 것을 금지한다 |
| 같은 약관 | "타인의 권리를 존중해 주세요" | 남의 콘텐츠를 이용한다고 권리를 갖게 되는 것은 아니다. 저작권법이 허용하는 범위이거나 권리자의 허락이 있어야 한다 |
| [네이버 게임 커뮤니티 가이드](https://game.naver.com/policy)(치지직에 적용) | "모두의 정당한 권리를 지지하며, 보호합니다" 단락 | 남의 저작물을 마음대로 별도 파일로 만들거나 인터넷에 올리거나 남에게 넘기면 법적 책임을 질 수 있다. 다시보기를 파일로 받는 일에 가장 가까운 글이다 |
| [치지직 개발자 센터 이용약관](https://developers.chzzk.naver.com/termsDetail)(공식 Open API) | 제4조, 제7조, 제8조, 제11조 | 공식 API의 종류와 호출 횟수는 회사가 정하고 그대로만 쓴다. 내부 API나 크롤링을 따로 말하는 조항은 없다 |

robots.txt: `chzzk.naver.com`은 모든 로봇에 `Allow: /`. `api.chzzk.naver.com`에는 robots.txt가 없다(404). 법적고지의 셋째 예외가 여기에 닿는지는 해석의 문제라 판단하지 않는다.

### 숲(SOOP)

| 문서 | 어디 | 요점 |
|---|---|---|
| [SOOP 이용약관](https://www.sooplive.com/policy/policy1.html)(시행 2026-07-20) | 제12조(이용자의 의무) ⑧항 | 서비스에서 얻은 정보를 회사의 사전 승낙 없이 서비스 이용 밖의 목적으로 복제하거나 출판·방송에 쓰거나 제3자에게 주는 것을 금지한다. 다시보기 정보와 채팅을 저장하는 일에 가장 가까운 조항이다 |
| 같은 약관 | 제12조 ⑧항 | 회사 승인 없이 다른 이용자의 개인정보를 수집하거나 저장하는 것을 금지한다. 채팅의 아이디와 닉네임이 여기에 닿을 수 있다 |
| 같은 약관 | 제22조(지식재산권) | 콘텐츠에 영상과 "방송시청 중 채팅자료"가 들어간다. 저작권은 원저작자에게 있다 |
| [SOOP 운영정책](https://www.sooplive.com/policy/policy6.html) | 규제항목의 저작권 침해, 자체기준 위반 | 방송하는 쪽의 기준이다. 수집이나 내려받기를 다루는 조항은 없다 |
| [SOOP Developers 이용약관](https://developers.sooplive.com/terms)(공식 Open API, 시행 2026-08-24) | 제11조(회원의 의무) 2항 | 개발자 회원에게 적용된다. 회사가 안내한 방법 말고 다른 방법으로 서비스에 접근하는 것, 이용자 정보를 무단으로 수집하는 것을 금지한다. 비공식 접근을 가장 직접 말하는 조항이다 |

제12조 ⑧항의 호에는 원문에 번호가 찍혀 있지 않다.

robots.txt: `www.sooplive.com`은 `Allow: /`, `vod.sooplive.com`은 `Disallow: /api/`. `api.m`, `api-channel`, `videoimg`에는 robots.txt가 없다(404).

숲 고객센터 공지에는 일부 다시보기를 플레이어 메뉴의 공식 내려받기로 받을 수 있다는 글이 있다고 한다(검색 발췌로만 봤다).

## 확인하지 못한 것

- **로그인한 상태의 응답.** 전부 로그인 없이 봤다. 성인 원고의 `userAdultStatus`·`adult_status`가 로그인하면 무엇으로 바뀌는지, 구독자 전용·유료 원고가 어떻게 오는지 모른다.
- **라이브 채팅.** 웹소켓이라 녹화에 없다.
- **한국어 방송의 치지직 자막.** 자막은 EWC 공식 채널의 영어 중계 다시보기에서만 봤다(`chzzk.md`의 "자막"). 한국어 방송에 자막이 붙으면 어떻게 오는지, 스트리머 채널에도 열리는지는 모른다.
- **치지직의 올린 영상(`UPLOAD`)의 채팅과 구독자 전용 원고.** 올린 영상은 검색(`/service/v2/search/videos`)으로 찾고 `v3/videos/{번호}`에서 `liveOpenDate: null`인 것만 확인했다(`chzzk.md`의 원고 정보). 채팅은 보지 않았고(`videoChatEnabled`는 `false`로 왔다), 구독자 전용 원고는 표본을 찾지 못했다.
- **숲에서 가려진 채팅.** 채팅 XML에서 가려졌다는 표시를 찾지 못했다. 치지직은 `messageStatusType`으로 온다.
- **숲 캐치 묶음(스토리)의 목록 응답.** 다시보기에서 나온 캐치들을 한 번에 받는 요청은 보지 않았다.
- **치지직 채팅 넘기기의 경계.** 같은 밀리초에 채팅이 여럿일 때 다음 쪽에서 빠지는지.
- **클립의 초가 정확히 클립의 시작인지.** 클립이 나온 다시보기와 초는 찾았다(치지직은 클립 카드, 숲은 클립의 원고 정보). 만든 시각과 견주면 시작으로 보이지만 화면을 나란히 놓고 보지는 않았다. 방송이 끝나기 전의 클립에는 둘 다 없다.
- **요청을 얼마나 자주 보내도 되는지.** 1초 간격으로 수십 번 부르는 동안 막히지 않았다는 것만 안다. 한도는 모른다.
- **치지직 스튜디오 이용약관**(스트리머용, `notice.naver.com/notices/CHZZK/29311`)과 치지직·숲 고객센터의 다시보기 내려받기 안내 원문.
- 그 밖에 필드마다 "보지 못했다"고 적은 것들.
