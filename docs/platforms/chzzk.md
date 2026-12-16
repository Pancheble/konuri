# 치지직 내부 API

2026-12-08에 로그인 없이 확인한 것이다. 브라우저(agent-browser)로 돌며 녹화한 요청과 `curl`로 직접 부른 응답을 같이 봤다. 찾은 방법과 녹화 파일은 [README](README.md)에, 라이브러리가 쓸 이름은 [names.md](names.md)에 있다.

konuri가 쓰는 것은 [원고 정보](#원고-정보)와 [다시보기 채팅](#다시보기-채팅) 둘이다. 나머지는 보이는 만큼 적었다.

## 공통

| 항목 | 내용 |
|---|---|
| 도메인 | `api.chzzk.naver.com`(거의 전부), `apis.naver.com`(댓글, 재생 수), `comm-api.game.naver.com`(라이브 채팅 토큰, 내 상태), `play.vod.naver.com`(재생 목록), `routing.chat.naver.com`(채팅 서버 고르기) |
| 응답 모양 | `{"code": 200, "message": null, "content": {...}}`. 오류면 HTTP 상태도 같이 바뀌고 `content`가 없다: `{"code": 404, "message": "동영상 정보가 존재하지 않습니다."}` |
| 헤더 | 브라우저 `User-Agent`가 있어야 한다. `curl` 기본 값으로 부르면 응답 없이 연결이 끊긴다. `Referer`와 쿠키는 없어도 된다 |
| 로그인 | 아래에 적은 것은 모두 로그인 없이 된다. 로그인은 네이버 쿠키(`NID_AUT`, `NID_SES`)로 하고, 이 쿠키를 넣었을 때의 응답은 확인하지 않았다 |
| 시각 | 글자열 날짜(`publishDate`, `liveOpenDate`)는 한국 시각 `YYYY-MM-DD HH:MM:SS`. `...At`으로 끝나는 것과 `messageTime`은 epoch 밀리초 |

번호와 아이디가 넷 있다. 헷갈리기 쉽다.

| 이름 | 예 | 뜻 |
|---|---|---|
| `videoNo` | `16549826` | 다시보기 번호. 주소 `chzzk.naver.com/video/{videoNo}`에 있는 것. API 경로에는 이것을 쓴다 |
| `videoId` | `590621A7…`(36자 16진수) | 네이버 동영상 재생 키. 재생 목록을 받을 때만 쓴다 |
| `channelId` | `8a59b34b…`(32자 16진수) | 스트리머 채널. 주소 `chzzk.naver.com/{channelId}`에 있는 것 |
| `chatChannelId`, `videoChatChannelId` | `N2uYc2` | 채팅방. 채널이 아니라 방송 한 번마다 바뀐다 |

## 원고 정보

`GET https://api.chzzk.naver.com/service/v3/videos/{videoNo}`

`v2`, `v3`, `v3.1` 모두 같은 모양으로 답한다. 웹 플레이어는 `v3.1`에 `?dt=<5자>`를 붙여 부르는데(`dt`의 뜻은 모른다), 없어도 된다. `v3.1`에만 `dab` 필드가 하나 더 있다. yt-dlp는 `v3`를 쓴다.

`content`의 주요 필드:

| 필드 | 예 | 뜻 |
|---|---|---|
| `videoNo`, `videoId` | 위 표 | 성인 원고를 로그인 없이 부르면 `videoId`가 `null` |
| `videoTitle` | `"ㅎㅇ.."` | 제목 |
| `videoType` | `"REPLAY"` | 다시보기. 올린 영상은 다른 값(목록의 `videoType=` 필터로 거른다) |
| `duration` | `16196` | 길이, **초** |
| `liveOpenDate` | `"2026-12-07 11:16:49"`(다시보기), `null`(올린 영상) | 방송 시작. 올린 영상은 `null`이다: `GET /service/v3/videos/16534292`(검색으로 찾은 `videoType: "UPLOAD"`, 2026-12-08 로그인 없이 확인, 올린 시각 `2026-12-06 15:50:57`). 코드는 `null`이면 올린 시각(`publishDateAt`)으로 채운다 |
| `publishDate`, `publishDateAt` | `"2026-12-07 15:51:59"`, `1796626319158` | 다시보기가 올라온 시각 |
| `channel` | `{channelId, channelName, channelImageUrl, verifiedMark, …}` | 스트리머 채널 |
| `videoCategory`, `videoCategoryValue`, `categoryType` | `"StarCraft_Remastered"`, `"스타크래프트 : 리마스터"`, `"GAME"` | 카테고리 아이디, 보이는 이름, 큰 갈래 |
| `tags`, `thumbnailImageUrl`, `readCount`, `livePv` | | 태그, 썸네일, 조회 수, 방송 때 본 수 |
| `adult`, `userAdultStatus` | `false`, `null` | 성인 제한. 성인 원고를 로그인 없이 부르면 `true`, `"NOT_LOGIN_USER"` |
| `videoChatEnabled`, `videoChatChannelId` | `true`, `"N2uYc2"` | 다시보기 채팅이 있는지 |
| `inKey` | (비밀 값) | 재생 목록을 받을 때 쓰는 잠깐짜리 키. 성인 원고를 로그인 없이 부르면 `null` |
| `vodStatus`, `blindType`, `paidProductId` | `"ABR_HLS"`, `null`, `null` | 인코딩 상태, 가려졌는지, 유료인지 |
| `prevVideo`, `nextVideo` | 목록 항목과 같은 모양 | 같은 채널의 앞뒤 다시보기 |
| `chapters`, `chapterActive` | `[]`, `false` | 챕터. 녹화한 원고에는 없었다 |

경우마다:

| 경우 | 응답 | 녹화 응답 |
|---|---|---|
| 보통 | HTTP 200 | `video.json` |
| 없는 원고 | HTTP 404, `{"code": 404, "message": "동영상 정보가 존재하지 않습니다."}` | `video-missing.json` |
| 채팅이 없는 옛 원고 | HTTP 200, `videoChatEnabled: false` | `video-no-chat.json`(2023-12-19 방송) |
| 성인 원고, 로그인 없이 | HTTP 200, `adult: true`, `userAdultStatus: "NOT_LOGIN_USER"`, `videoId`와 `inKey`가 `null` | `video-adult-logged-out.json` |

성인 원고도 정보와 채팅은 로그인 없이 온다. 막히는 것은 재생뿐이다.

### 웹 코드에서 찾은 값과 필드

원고 정보에 있지만 위 표에 없는 것 가운데 konuri에 닿을 만한 것. 값의 목록은 웹 코드(`index-*.js`)에서 뽑았고 직접 본 것은 따로 적었다.

| 필드 | 본 값 | 뜻 |
|---|---|---|
| `userAdultStatus` | `null`, `"NOT_LOGIN_USER"` | 코드의 목록: `ADULT`, `NOT_LOGIN_USER`, `NOT_REAL_NAME_AUTH`, `AGE_RESTRICTION`, `GROUP_ID` |
| `aiCaptionActive` | `false`, `true` | AI 자막이 있는지. 참은 EWC 공식 채널의 다시보기에서만 봤다. 아래 "자막" |
| `membershipBenefitType` | `"NONE"` | 코드에 `MEMBER_ONLY`가 있다(구독자 전용으로 보인다. 보지 못했다) |
| `playbackType`, `liveRewindPlaybackJson` | `"VOD"`, `null` | 방송 중 되감기용. `GET /service/v1/videos/{videoNo}/live-rewind/auto-play-info`가 코드에 있다(부르지 않았다) |
| `watchTimeline` | `null` | 목록에서 "어디까지 봤는지"를 그리는 데 쓴다. 로그인해야 채워질 것이다 |
| `paidPromotion`, `paidProduct` | `false`, `null` | 유료 광고 표시, 유료 상품 |

## 다시보기 채팅

`GET https://api.chzzk.naver.com/service/v1/videos/{videoNo}/chats?playerMessageTime={밀리초}`

| 파라미터 | 뜻 |
|---|---|
| `playerMessageTime` | 원고 재생 시각(밀리초). 이 시각 **뒤**의 채팅을 준다. 빼면 0으로 친다 |
| `previousVideoChatSize` | 그 시각 **앞**의 채팅을 몇 개 같이 줄지. 웹 플레이어는 50을 넣는다(중간으로 건너뛰었을 때 화면을 채우려고). 처음부터 끝까지 받을 때는 뺀다 |

`content`:

| 필드 | 뜻 |
|---|---|
| `videoChats` | 채팅 목록. 한 번에 200개까지, 재생 시각 순서 |
| `nextPlayerMessageTime` | 다음에 넣을 `playerMessageTime`. 이번 쪽 마지막 채팅의 시각이다. 마지막 쪽이면 `null` |
| `previousVideoChats` | `previousVideoChatSize`를 넣었을 때 앞쪽 채팅. 안 넣으면 `[]` |

넘기는 법: `playerMessageTime=0`으로 시작해서 `nextPlayerMessageTime`을 그대로 다음 요청에 넣고, `null`이 오면 끝낸다. 다음 쪽은 그 시각보다 뒤의 채팅부터 온다(녹화한 두 쪽에서 517245 다음이 518324). 같은 밀리초에 채팅이 둘 이상 걸쳐 있을 때 빠지는지는 확인하지 못했다.

채팅 하나:

| 필드 | 예 | 뜻 |
|---|---|---|
| `playerMessageTime` | `28756` | 원고 재생 시각, **밀리초** |
| `messageTime` | `1796609841756` | 실제로 친 시각, epoch 밀리초 |
| `content` | `"밥 하"` | 내용 |
| `userIdHash` | 32자 16진수 | 시청자 |
| `profile` | JSON이 **글자열로** 들어 있다 | `nickname`, `userRoleCode`(`common_user` 등), `badge`, `streamingProperty`, `viewerBadges`. 익명 후원이면 `null` |
| `extras` | JSON이 **글자열로** 들어 있다 | `chatType`, `osType`, `emojis`(이모티콘 이름 → 그림 주소), `extraToken`. 후원이면 `payAmount`, `donationType`(`CHAT`, `VIDEO`), `isAnonymous`, `nickname`, `weeklyRankList`(다른 시청자의 아이디와 닉네임이 든 글자열). 구독이면 `month`, `tierName`, `nickname` |
| `messageTypeCode` | `1` | 1 채팅, 10 후원, 11 구독. 한 원고의 40쪽(8,000개)에서 본 것은 이 셋이다(7,785 / 212 / 3). 미션 후원도 10으로 오고 `extras`에 `missionDonationType`, `missionText`가 더 있다 |
| `messageStatusType` | `"NORMAL"` | **`"CBOTBLIND"`는 클린봇이 가린 채팅이다. 가려졌어도 `content`에 글이 그대로 온다**(8,000개 중 44개, 녹화 응답 `chats-0.json`에도 하나 있다). 웹 코드에는 `BLIND`, `HIDDEN`도 있다(보지 못했다). `NORMAL`이 아닌 것은 화면에 보이지 않던 글이니 라이브러리가 표시해 줘야 한다 |
| `chatChannelId` | `"N2uYc2"` | 채팅방 |

경우마다:

| 경우 | 응답 | 녹화 응답 |
|---|---|---|
| 보통 | HTTP 200, 200개씩 | `chats-0.json`, `chats-1.json`(이어지는 두 쪽) |
| 마지막 쪽 | HTTP 200, `nextPlayerMessageTime: null` | `chats-last.json` |
| 채팅이 없는 옛 원고 | HTTP 200, `videoChats: []`, `nextPlayerMessageTime: null` | `chats-no-chat.json` |
| 원고 길이를 넘긴 시각 | HTTP 400, `"다시보기 동영상의 재생구간이 아닙니다."` | `chats-out-of-range.json` |
| 없는 원고 | HTTP 404, 원고 정보와 같은 글 | |

채팅이 없는 원고는 채팅 응답만으로는 "조용한 원고"와 구분되지 않는다. 원고 정보의 `videoChatEnabled`로 구분한다. 조사에서는 2024-09-12 이후 방송부터 다시보기 채팅이 있다고 했고, 2023-12-19 방송에 없는 것까지만 직접 봤다.

## 채널 정보

`GET https://api.chzzk.naver.com/service/v1/channels/{channelId}`(녹화 응답 `channel.json`)

`content`: `channelId`, `channelName`, `channelImageUrl`, `channelDescription`, `followerCount`, `openLive`(지금 방송 중인지), `verifiedMark`, `verifiedMarkType`(`"PARTNER"` 등), `channelType`, `subscriptionAvailability`.

채널 화면이 같이 부르는 것:

| 엔드포인트 | 내용 |
|---|---|
| `/service/v1/channels/{channelId}/data?fields=…` | 채널 홈에 띄울 것. `fields`에 `banners`, `topExposedVideos`, `socialLinks`, `channelHistory`, `playlistExposure` 등을 쉼표로 |
| `/service/v1/channels/{channelId}/live-schedule` | 방송 일정 `{schedules: []}` |
| `/service/v1/channels/{channelId}/announcements`, `/chat-rules`, `/cafe-connection` | 공지, 채팅 규칙, 연결된 카페 |
| `/service/v1/channels/{channelId}/live-recommended` | 추천 방송 |
| `/commercial/v1/channels/{channelId}/donation/rank/weekly`, `/monthly`, `/service/v1/channels/{channelId}/log-power/rank/…` | 후원·통나무 파워 순위(시청자 닉네임이 들어 있다) |
| `apis.naver.com/nng_main/nng_comment_api/v1/type/CHANNEL_POST/id/{channelId}/comments?limit=10&offset=0&orderType=DESC&pagingType=PAGE` | 커뮤니티 글 |
| `apis.naver.com/nng_main/nng_comment_api/v1/type/STREAMING_VIDEO/id/{videoNo}/comments?limit=30&offset=0&orderType=DESC&pagingType=PAGE` | 다시보기 댓글. 로그인 없이 받아진다(2026-12-16). `content.comments`에 `data[]`(`comment`: `commentId`, `content`, `createdDate`(`20261215105201`), `replyCount`, `parentCommentId`, `deleted`. `user`: 시청자), `totalCount`, `commentCount`, `page.next`가 있다. `totalCount`가 `data`로 받은 수보다 큰 영상이 22개(24개 가운데)다. 목록 응답에 없는 댓글이 있는 것으로 보인다(쪽 크기 10으로 받아도 같은 수였다). 그 댓글이 무엇인지와 로그인이 필요한지는 확인하지 않았다([comments.md](../bench/comments.md)). 세어 본 것은 [comments.md](../bench/comments.md) |

## 다시보기 목록

`GET https://api.chzzk.naver.com/service/v1/channels/{channelId}/videos?sortType=LATEST&pagingType=PAGE&page=0&size=24`(녹화 응답 `videos.json`)

| 파라미터 | 뜻 |
|---|---|
| `page` | 쪽 번호, **0부터** |
| `size` | 한 쪽 크기. 웹은 18, 24, 30을 쓴다 |
| `sortType` | `LATEST`(최신순), `POPULAR`(조회수순). 확인했다. 다른 값은 400(`잘못된 값을 입력했습니다.`) |
| `videoType` | 비우면 전부. `REPLAY`(다시보기만), `UPLOAD`(올린 영상만). 확인했다. 다른 값은 400. 웹 코드에는 `YOUTUBE`도 있다 |
| `publishDateAt` | 웹은 비워 보낸다 |

`content`: `{page, size, totalCount, totalPages, data: [...]}`. `page`가 `totalPages - 1`이면 끝이다.

항목의 필드는 원고 정보의 앞부분과 같다: `videoNo`, `videoId`, `videoTitle`, `videoType`, `duration`, `publishDate`, `publishDateAt`, `channel`, `adult`, `thumbnailImageUrl`, `videoCategory…`, `readCount`, `livePv`. `liveOpenDate`, `videoChatEnabled`, `inKey`는 목록에 없다.

## 클립

| 엔드포인트 | 내용 |
|---|---|
| `GET /service/v1/channels/{channelId}/clips?filterType=ALL&orderType=RECENT&size=50` | 채널의 클립. `orderType`은 `RECENT`, `POPULAR`. 다음 쪽은 응답의 `page.next`(`{clipUID}`)를 쿼리에 그대로 넣는다(웹은 인기순에서 `readCount`도 같이 보낸다). `page.next`가 `null`이면 끝 |
| `GET /service/v1/clips/{clipUID}/detail?optionalProperties=OWNER_CHANNEL` | 클립 하나. `clipUID`, `videoId`, `clipTitle`, `duration`(초), `createdDate`, `adult`, `vodStatus`, `optionalProperty.ownerChannel`. `optionalProperties`는 `COMMENT`, `PRIVATE_USER_BLOCK`, `PENALTY`, `MAKER_CHANNEL`, `OWNER_CHANNEL`을 되풀이해 넣는다 |
| `POST /service/v1/clips/detail-bulk` | 여러 클립을 한 번에(본문은 녹화되지 않았다) |
| `GET /service/v1/home/recommended/clips?filterType=WITHIN_1_DAY&orderType=RECOMMEND&next=` | 인기 클립 |
| `GET https://creatorhub-api.naver.com/api/v9.0/clipviewer/card?serviceType=CHZZK&seedMediaId={videoId}` | 클립 플레이어(네이버 숏폼 뷰어)의 카드. **클립이 나온 다시보기와 초가 여기에 있다.** 아래(녹화 응답 `clip-card.json`) |

클립 주소는 `chzzk.naver.com/clips/{clipUID}`다.

### 클립이 나온 다시보기와 초

`/service/v1/clips/…`와 `/service/v1/play-info/clip/{clipUID}`에는 없다. 클립 플레이어가 부르는 카드에 있다(확인했다).

1. 클립 목록이나 `detail`에서 `videoId`(재생 키, 36자)를 얻는다.
2. `GET https://creatorhub-api.naver.com/api/v9.0/clipviewer/card?serviceType=CHZZK&seedMediaId={videoId}`. 로그인도 User-Agent도 필요 없다. `serviceType`을 빼면 500이 온다. 웹은 `mediaType=SHORT_FORM&panelType=sdk_chzzk` 등을 더 보내지만 없어도 같다.
3. `body.card.content.extraLinks`에서 `type`이 `"TEXT"`인 것의 `link`가 `https://chzzk.naver.com/video/{videoNo}?currentTime={초}`다. 화면의 "원본 영상 보기"가 가는 곳이다. `title`은 그 다시보기의 제목이다.

| 경우 | `extraLinks`의 `TEXT` 링크 |
|---|---|
| 다시보기가 있는 클립 | `…/video/11276041?currentTime=11583`. `currentTime`은 **초**이고 다시보기 처음부터 센다 |
| 방송이 아직 끝나지 않은 클립(다시보기가 아직 없다) | `…/live/{channelId}`. 번호도 초도 없다 |
| 방송 중에 만든 클립 가운데 링크가 아예 없는 것 | `extraLinks`에 `GENRE`만 있다(2026-12-10 `bqMgzivPq5`, `wLDLCMZghI`) |
| 없는 `seedMediaId` | HTTP 200에 `header.code: 0`인데 `body.card.content.mediaId`가 넣은 것과 다르다(추천 카드가 온다). `mediaId`가 같은지 봐야 한다 |

- `currentTime`은 클립이 시작하는 곳으로 보인다. 클립 여섯 개 중 다섯에서 `(클립의 createdDate − 다시보기의 liveOpenDate) − currentTime`이 늘 클립 길이보다 컸다(106~270초). 화면을 나란히 놓고 견줘 보지는 않았다.
- 나머지 하나는 방송이 끝나고 15시간쯤 뒤에 만든 클립이었는데 같은 모양으로 왔다.
- 카드에는 클립을 만든 사람(`channel.editorId`, `channel.editorName`)과 재생 목록(`vod.playback`, 서명된 주소)도 들어 있다. 녹화 응답에서는 만든 사람을 가짜로 바꾸고 `vod`, `reportUrl`, `mobileEndUrl`을 뺐다.
- 채널의 클립 목록에는 나온 곳이 없다. 클립마다 카드를 불러야 한다. 2026-12-10에 채널 하나의 최근 클립 14개를 보니 다른(옛) 다시보기를 가리키는 클립도 섞여 있었다(다시보기를 보며 만든 것). 그래서 "이 원고의 클립"은 만든 시각만으로는 가를 수 없고 카드의 번호를 본다.
- 응답의 겉이 치지직과 다르다: `{header: {code, message}, body}`.

## 라이브

| 엔드포인트 | 내용 |
|---|---|
| `GET /service/v3/channels/{channelId}/live-detail` | 지금 방송. `liveId`, `liveTitle`, `status`(`OPEN`/`CLOSE`), `openDate`, `concurrentUserCount`, `chatChannelId`, `livePlaybackJson`(JSON 글자열, 재생 주소), `adult`, `channel`. `curl`로 확인했다(웹은 화면을 그릴 때 서버에서 부르는지 녹화에 없었다) |
| `GET /polling/v3.1/channels/{channelId}/live-status` | 방송 상태를 가볍게. 플레이어가 주기적으로 부른다 |
| `POST /service/live-status` | 여러 채널이 방송 중인지 한 번에 |
| `GET /service/v1/lives?size=20&sortType=POPULAR` | 방송 목록. `sortType`은 `POPULAR`, `RECOMMEND`. 다음 쪽은 `page.next`(`{concurrentUserCount, liveId}`)를 쿼리에 넣는다 |
| `GET /service/v1/live/{liveId}/auto-play-info`, `/service/v1/lives/{liveId}/ads/current` | 홈 자동 재생, 광고 |
| `GET comm-api.game.naver.com/nng_main/v1/chats/access-token?channelId={chatChannelId}&chatType=STREAMING` | 라이브 채팅에 붙을 토큰. 로그인 없이도 준다(읽기만) |
| `GET routing.chat.naver.com/routing/getRouting?serviceId=game` | 채팅 서버 고르기 |

라이브 채팅은 웹소켓으로 온다. HAR에는 웹소켓이 담기지 않아 메시지 모양은 적지 못했다.

## 검색과 홈

| 엔드포인트 | 내용 |
|---|---|
| `GET /service/v1/search/channels?keyword=…&offset=0&size=33` | 채널 검색 |
| `GET /service/v2/search/videos?keyword=…&offset=0&size=18&playTime=ALL&sort=RELEVANCE_DESC` | 영상 검색. `content.total`, `page.next` |
| `GET /service/v1/search/lives?keyword=…&offset=0&size=18`, `/service/v1/search/clips?…` | 방송, 클립 검색 |
| `GET /service/v1/categories/live?size=6`, `/service/v1/topics`, `/service/v2/topics/HOME/sub-topics/HOME/main` | 카테고리, 홈 |
| `GET /service/v1/server-time`, `/service/v1/client-config` | 서버 시각 `{serverTimestamp}`, 웹 설정 |

검색은 `offset`과 `size`로 넘긴다.

## 재생(yt-dlp가 하는 일)

`GET https://play.vod.naver.com/v3/playback/{videoId}?key={inKey}&sid=2099&…`가 DASH 목록(XML)을 준다. 화질마다 서명된 HLS 주소(`…m3u8?_lsu_sa_=…`)가 들어 있고 하루쯤 뒤에 만료된다. 영상과 소리는 yt-dlp에 맡기지만(ADR-0004), 2026-12-08에 yt-dlp 2026.12.06의 치지직 추출기가 이 목록을 못 읽고 `KeyError: 'sourceURL'`로 죽었다(오디오 `Initialization`에 `sourceURL`이 없다). 그래서 라이브러리는 `Chzzk.audio_url`로 이 목록에서 소리 주소만 꺼낸다:

- 요청에 `Accept`를 안 주면 JSON, `application/dash+xml`을 주면 XML로 온다(같은 내용). 라이브러리는 JSON을 읽는다.
- `AdaptationSet`(`mimeType: "audio/mp4"`)의 `Representation`에 `bandwidth`(128000을 봤다)와 서명된 주소 둘이 있다: `BaseURL`(소리만 든 `.m4a` 파일 하나, 범위 요청이 된다. 10분에 9.4MB)과 `nvod:m3u`(HLS). **HLS는 조각 주소에 서명 쿼리가 안 붙어서 yt-dlp가 받지 못한다**(조각이 비어 "The downloaded file is empty"). 그래서 `BaseURL`을 쓴다.
- 영상+소리 `AdaptationSet`(`video/mp2t`)에는 화질마다 `nvod:m3u`가 있다.
- 성인 원고를 로그인 없이 부르면 원고 정보의 `videoId`와 `inKey`가 `null`이라 못 받는다.

응답에 서명 값이 가득해서 HAR에서도 뺐다. 녹화 응답 `playback.json`은 소리와 영상(`video/mp4`) `AdaptationSet`만 남기고 서명 값과 `inKey`를 `REDACTED`로 가린 것이다.

`video/mp4` `AdaptationSet`의 `Representation`(`PD_144P…`, `PD_720P…`, `PD_1080P…`)은 `BaseURL`이 mp4 파일 하나(소리 포함, 서명된 주소)다. HTTP 범위 요청이 돼서 PyAV(ffmpeg 계열)가 중간으로 건너뛰어 그 구간만 읽는다(2026-12-08 4.5시간짜리 720p에서 20분 지점부터 30초를 5초에 읽었다. ffmpeg 실행 파일은 필요 없다). 라이브러리는 `Chzzk.video_url`로 높이 480 이상 중 가장 낮은 화질의 주소를 꺼낸다. `video/mp2t`(`nvod:m3u`, HLS)도 있지만 조각 주소에 서명이 안 붙는 점은 소리와 같아서 쓰지 않는다.

## 자막(받아쓴 말)

원고 정보의 `aiCaptionActive`가 참인 원고에는 자막 파일이 있다. **재생 정보 안에 주소가 들어 있고**, 따로 자막을 주는 API는 없다. 플레이어 코드(`player-vendor-*.js`의 `_createTextTrack`)에서 찾아 직접 받아 확인했다. 로그인 없이 온다.

1. `GET https://play.vod.naver.com/v3/playback/{videoId}?key={inKey}`(원고 정보의 `videoId`, `inKey`. `key`만 넣어도 온다. 빼면 400)
2. 응답(XML)의 `nvod:SubtitleSet`에서 주소를 꺼낸다:

```xml
<nvod:SubtitleSet type="text/vtt">
  <nvod:Subtitle lang="en-US"><nvod:Creator type="stt"/><nvod:Source type="string">https://resources-rmcnmv.pstatic.net/glive/c/read/v2/VOD_ALPHA/{날짜}/{…}_en_US_stt.vtt</nvod:Source></nvod:Subtitle>
  <nvod:Subtitle lang="ko-KR"><nvod:Creator type="stt"/><nvod:Source type="string">…_ko_KR_stt.vtt</nvod:Source></nvod:Subtitle>
</nvod:SubtitleSet>
```

3. 그 주소를 `GET`하면 WebVTT 파일 하나가 온다(녹화 응답 `subtitle-ko.vtt`는 앞 41줄만 자른 것). 주소에 서명 값이 없고 User-Agent 없이도 온다.

- 원고 전체가 **파일 하나**다(숲처럼 30분씩 나뉘지 않는다). 시각은 `00:38:19.865 --> 00:38:21.995` 꼴이고 영상의 재생 시각이다. 1시간 24분 원고에 570줄쯤, 한 줄이 1~4초이고, 읽어 본 구간에서는 숲과 달리 이웃한 줄끼리 겹치지 않았다. 첫 줄은 0초의 빈 줄이다.
- `nvod:Creator`의 `type`은 본 것 모두 `stt`(플레이어가 "자동 생성"으로 보여 준다)였다. 코드에는 `auto`(자동 번역), `fan`(팬 자막)도 있다.
- **본 것은 EWC 공식 채널 다섯 곳의 다시보기 25개뿐이다**(제목에 `[EN/SUB]`). 영어 중계라 `en-US`가 받아쓴 원문이고 `ko-KR`은 번역이다(둘 다 `type`은 `stt`). 셋을 받아 봤고 셋 다 두 언어가 있었다. 웹의 안내 글도 "치지직 AI 자막은 일부 경기에 한해 제공"이라고 한다.
- 홈과 검색으로 모은 다른 원고는 416번 봐서(다시보기 262, 올린 영상 154. 두 번에 나눠 모아 겹친 것이 있을 수 있다) 모두 `aiCaptionActive: false`였고, 그런 원고의 재생 정보에는 `nvod:SubtitleSet`이 없다(하나를 받아 봤다). **스트리머의 보통 다시보기에는 자막이 없다고 봐야 한다.**
- `aiCaptionActive`는 목록 응답에 없다. 원고 정보를 불러야 안다.

## 그 밖에 본 것

화면이 부르지만 konuri와 멀어 이름만 적는다: `/service/v1/home/skins`, `/service/v1/banners`, `/service/v1/program-schedules/coming`, `/service/v1/streamer-partners/recommended`, `/service/v1/paid-product/init`, `/service/v1/badges/assets…`, `/service/v2/nickname/color/codes`, `/commercial/v1/cheat-key/status`, `/commercial/v1/offerwall/total-reward`, `/commercial/v1/streamer-shop/{channelId}/products`, `/service/v1/channels/{channelId}/donations/…`, `/polling/v1/watch-event/{live|video|clip}`(시청 기록 보내기), `comm-api.game.naver.com/nng_main/v1/user/getUserStatus`(내 로그인 상태), `apis.naver.com/nng_main/nng_comment_api/v1/type/STREAMING_VIDEO/id/{videoNo}/comments`(다시보기 댓글), `apis.naver.com/rmcnmv/rmcnmv/PlayCount.json`(재생 수 올리기).
