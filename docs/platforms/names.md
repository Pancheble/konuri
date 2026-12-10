# 통일된 이름

치지직과 숲은 같은 것을 다르게 부르고, 숲은 도메인마다도 다르게 부른다. platforms 라이브러리(`konuri_platforms`)가 돌려주는 타입은 여기 이름을 쓴다(#5, #6). 원래 이름과 응답 모양은 [chzzk.md](chzzk.md), [soop.md](soop.md)에 있다.

정하는 기준:

- 파이썬 이름이라 `snake_case`.
- 시각과 길이는 **초**(소수). 계약(`konuri.contract`)의 받아쓰기 줄이 초를 쓴다.
- 날짜는 시간대가 붙은 `datetime`. 두 플랫폼 모두 한국 시각 글자열이나 epoch로 준다.
- 번호와 아이디는 글자열. 치지직은 숫자와 16진수, 숲은 숫자와 영문 아이디가 섞여 있다.
- 플랫폼 말(`videoNo`, `title_no`, `bj`, `station`)은 타입 밖으로 내보내지 않는다.

konuri의 말로 "원고"인 것을 라이브러리는 `Video`라고 부른다. 라이브러리는 konuri 밖에서도 쓰는 독립 패키지이고(ADR-0004), 두 플랫폼 API가 다시보기·올린 영상·클립을 한 엔드포인트로 주기 때문이다. konuri 쪽 어댑터가 `Video`를 원고 정보로 옮긴다.

## 타입과 필드

### `Video`: 영상 하나의 정보

| 통일된 이름 | 타입 | 뜻 | 치지직 | 숲 |
|---|---|---|---|---|
| `platform` | `"chzzk"`, `"soop"` | 플랫폼 | | |
| `id` | `str` | 주소에 있는 번호 | `videoNo` | `title_no` |
| `title` | `str` | 제목 | `videoTitle` | `title` |
| `kind` | `"replay"`, `"upload"`, `"clip"` | 다시보기인지 | `videoType`(`REPLAY`) | `file_type`(`REVIEW`, `CLIP`) |
| `channel` | `Channel` | 스트리머 채널 | `channel` | `bj_id`, `writer_nick` |
| `duration` | `float` 초 | 전체 길이 | `duration`(초) | `total_file_duration`(밀리초) ÷ 1000 |
| `started_at` | `datetime` | 방송 시작 | `liveOpenDate` | `broad_start` |
| `published_at` | `datetime` | 영상이 올라온 시각 | `publishDateAt`(epoch 밀리초) | `write_timestamp`(epoch 초) |
| `category` | `str`, 없으면 `None` | 카테고리의 보이는 이름 | `videoCategoryValue` | `cate_name` |
| `thumbnail_url` | `str`, 없으면 `None` | 썸네일 | `thumbnailImageUrl` | `thumb` |
| `adult` | `bool` | 성인 제한 | `adult` | `grade == 19` |
| `login_required` | `bool` | 지금 로그인 상태로는 재생할 수 없음 | `userAdultStatus == "NOT_LOGIN_USER"` | `adult_status == "notLogin"` |
| `has_chat` | `bool` | 다시보기 채팅이 있음 | `videoChatEnabled` | `show_chat == "Y"` |
| `has_transcript` | `bool` | 플랫폼이 받아쓴 자막이 있음 | `aiCaptionActive`(EWC 공식 채널 다시보기에서만 참을 봤다) | `is_subtitle` |
| `parts` | `list[VideoPart]` | 영상을 이루는 파일들, 순서대로 | 항상 하나 | `files` |
| `clipped_from` | `str`, 없으면 `None` | 클립이 나온 다시보기의 `id`. 클립이 아니거나 다시보기가 아직 없으면 `None` | 클립 카드 `extraLinks`의 `…/video/{videoNo}` | `original_vod` |
| `clipped_at` | `float` 초, 없으면 `None` | 그 다시보기의 처음부터 센, 클립이 시작하는 곳 | 같은 링크의 `currentTime` | `clip_seek_time` |

### `VideoPart`: 영상을 이루는 파일 하나

숲은 원고 하나가 파일 여러 개로 오고 채팅도 파일마다 따로다. 치지직은 파일이 하나뿐이지만 같은 모양으로 맞춘다.

| 통일된 이름 | 타입 | 뜻 | 치지직 | 숲 |
|---|---|---|---|---|
| `order` | `int` | 순서, 1부터 | `1` | `file_order` |
| `offset` | `float` 초 | 영상 처음부터 이 파일 시작까지 | `0.0` | 앞 파일들의 `duration` 합 ÷ 1000 |
| `duration` | `float` 초 | 이 파일의 길이 | `Video.duration`과 같음 | `duration`(밀리초) ÷ 1000 |
| `started_at` | `datetime`, 없으면 `None` | 이 파일이 시작한 실제 시각 | `liveOpenDate` | `file_start` |
| `chat_key` | `str`, 없으면 `None` | 채팅을 받을 때 쓰는 것 | `videoNo` | `files[].chat`(주소). 채팅이 없으면 키가 없다 |
| `transcript_key` | `str`, 없으면 `None` | 자막을 받을 때 쓰는 것 | 없음(자막 주소는 재생 정보의 `nvod:SubtitleSet`에서 꺼낸다) | `files[].file_info_key` |

### `Channel`

| 통일된 이름 | 타입 | 뜻 | 치지직 | 숲 |
|---|---|---|---|---|
| `id` | `str` | 채널 주소에 있는 아이디 | `channelId`(32자 16진수) | `bj_id`·`user_id`·`userId`(영문 아이디) |
| `name` | `str` | 스트리머 이름 | `channelName` | `writer_nick`·`user_nick`·`userNick` |
| `image_url` | `str`, 없으면 `None` | 프로필 그림 | `channelImageUrl` | `profile_image`·`profileImage` |

### `Clip`: 클립 하나

채널의 클립 목록과 "원고에서 나온 클립"이 돌려주는 것. 클립 자체의 정보는 `Video`(숲 `view`)로도 받을 수 있지만, 목록에서 바로 쓰는 것만 추렸다.

| 통일된 이름 | 타입 | 뜻 | 치지직 | 숲 |
|---|---|---|---|---|
| `platform` | `"chzzk"`, `"soop"` | 플랫폼 | | |
| `id` | `str` | 클립 주소에 있는 것 | `clipUID` | `title_no`·`titleNo` |
| `title` | `str` | 제목 | `clipTitle` | `title` |
| `duration` | `float` 초 | 클립 길이 | `duration`(초) | `total_file_duration`(밀리초) ÷ 1000 |
| `created_at` | `datetime` | 클립을 만든 시각 | `createdDate` | 목록의 `regDate` |
| `clipped_from` | `str`, 없으면 `None` | 클립이 나온 다시보기의 `id`. 다시보기가 아직 없거나 연결이 비어 있으면 `None` | 클립 카드 `extraLinks`의 `TEXT` 링크 `…/video/{videoNo}` | `original_vod` |
| `clipped_at` | `float` 초, 없으면 `None` | 그 다시보기의 처음부터 센, 클립이 시작하는 곳 | 같은 링크의 `currentTime` | `clip_seek_time` |

정렬(`ClipOrder`): `"popular"`는 치지직 `orderType=POPULAR`, 숲 `orderBy=read_cnt`(조회수). `"recent"`는 치지직 `RECENT`, 숲 `reg_date`. 순서는 플랫폼이 주는 대로 쓴다.

라이브러리가 하는 일:

| 메서드 | 하는 일 |
|---|---|
| `clips(채널, order, count)` | 채널의 클립을 `count`개. 목록에 나온 곳이 없어서 클립마다 치지직은 클립 카드, 숲은 원고 정보를 한 번씩 더 받는다 |
| `video_clips(원고)` | 그 원고에서 나온 클립. 채널의 클립을 최신순으로 넘기다가 `created_at`이 원고의 `started_at`보다 앞인 클립이 나오면 멈추고, `clipped_from`이 그 원고인 것만 남긴다. 다시보기를 보고 나중에 만든 클립도 있어서 방송이 끝난 뒤 만든 것도 확인한다. 없으면 빈 목록 |
| `clip_chats(클립)` | 클립 구간의 채팅(`ChatMessage`). **`time`은 클립 처음부터 센 초**다. 숲은 클립이 갖고 있는 채팅을 읽는다(`t`가 이미 클립 처음부터다). 치지직은 `clipped_from` 다시보기의 채팅을 `clipped_at`부터 `clipped_at + duration`까지 받아 `clipped_at`을 뺀다. 연결이 비었거나 다시보기가 내려갔거나(HTTP 404) 채팅이 없는 클립은 빈 목록 |

### `ChatMessage`: 채팅 하나

| 통일된 이름 | 타입 | 뜻 | 치지직 | 숲 |
|---|---|---|---|---|
| `time` | `float` 초 | **영상의 재생 시각**(클립 채팅이면 클립 처음부터) | `playerMessageTime`(밀리초) ÷ 1000 | `VideoPart.offset` + `<t>`(초) |
| `sent_at` | `datetime`, 없으면 `None` | 실제로 친 시각 | `messageTime`(epoch 밀리초) | 없음. `file_start` + `<t>`로 구할 수 있다 |
| `kind` | `"chat"`, `"donation"`, `"subscription"`, `"emoticon"` | 종류 | `messageTypeCode` 1, 10, 11 | 태그 `chat`, `balloon`, `ogq` |
| `text` | `str` | 내용. 없으면 빈 글자열 | `content` | `<m>` |
| `user_id` | `str`, 없으면 `None` | 시청자 | `userIdHash` | `<u>`, `<s>`에서 `(2)` 같은 꼬리를 뗀 것 |
| `nickname` | `str`, 없으면 `None` | 시청자 닉네임 | `profile` 안의 `nickname`(익명 후원은 `profile`이 `null`) | `<n>`, `<sn>` |
| `amount` | `int`, 없으면 `None` | 후원 크기. 단위가 다르다 | `extras` 안의 `payAmount`(원) | `<balloon>`의 `<c>`(별풍선 개수) |
| `hidden` | `bool` | 플랫폼이 가려서 화면에 보이지 않던 글 | `messageStatusType != "NORMAL"`(`CBOTBLIND` 등. 글은 그대로 온다) | 늘 `False`(가려진 표시를 찾지 못했다) |

### `TranscriptLine`: 자막 한 줄

| 통일된 이름 | 타입 | 뜻 | 치지직 | 숲 |
|---|---|---|---|---|
| `time` | `float` 초 | **영상의 재생 시각** | WebVTT 줄의 시작 시각 | `VideoPart.offset` + `pos`(초) |
| `text` | `str` | 받아쓴 말 | WebVTT 줄의 글(겹치지 않는다) | `msg`(이웃한 줄과 겹친다) |

숲은 다시보기마다 있고, 치지직은 EWC 공식 채널의 다시보기에서만 봤다. 주인 결정(2026-12-08)으로 참고용으로 가지고 있는다.

모르는 종류(`messageTypeCode`의 다른 값, 다른 태그)는 버리지 말고 `"chat"`이 아닌 것으로 표시하거나 건너뛰되, 어떻게 했는지 라이브러리 이슈에서 정한다.

## 이름은 같은데 뜻이 다른 것

| 이름 | 어디 | 뜻 |
|---|---|---|
| `duration` | 치지직 원고 정보·목록·클립 | 초 |
| | 숲 `files[].duration`, `total_file_duration`, `totalFileDuration` | 밀리초 |
| | 숲 검색(`sch`)의 `duration` | `"2:49:36"` 같은 글자열 |
| `file_start` | 숲 다시보기의 `files[]` | 그 파일이 시작한 시각 |
| | 숲 클립의 `files[0]` | 클립을 만든 시각(클립이 시작한 시각이 아니다) |
| `bj_id`, `writer_id` | 숲 다시보기 | 스트리머 |
| | 숲 클립 | 클립을 만든 시청자. 스트리머는 `copyright_id` |
| `title` | 숲 원고 정보 | 제목 |
| | 숲 `title_no`, `titleNo`, `nTitleNo`의 "title" | 제목이 아니라 영상(게시물) 번호 |
| `videoId` / `videoNo` | 치지직 | `videoNo`가 주소의 번호, `videoId`는 재생 키. "아이디"라는 이름인데 API 경로에 쓰는 것은 `videoNo`다 |
| `channel` | 치지직 `channelId` | 스트리머 채널(32자) |
| | 치지직 `chatChannelId`, `videoChatChannelId` | 채팅방(6자). 방송마다 바뀐다 |
| `user_id` | 숲 목록·방송국·검색의 `user_id` | 스트리머 |
| | 숲 채팅의 `<u>`, 댓글의 `user_id` | 시청자 |
| `grade` | 숲 원고 정보·목록의 `grade` | 연령 등급(0, 19) |
| | 숲 방송국의 `grade`, `emblem.grade` | 스트리머 등급 |
| `category` | 치지직 `videoCategory` | 카테고리 아이디(`StarCraft_Remastered`). 보이는 이름은 `videoCategoryValue` |
| | 숲 `category` | 번호(`"00320000"`). 이름은 `cate_name`, `category_name`은 영어 경로 |
| `page` | 치지직 다시보기 목록 | 0부터 |
| | 숲 `api-channel`, `chapi` | 1부터 |
| | 치지직 클립·방송 목록의 `page` | 번호가 아니라 `{next, prev}` 커서 |
| `status` | 치지직 방송의 `status` | 방송 중인지(`OPEN`, `CLOSE`) |
| | 치지직 `vodStatus`, 숲 `flag` | 인코딩이 끝났는지(`ABR_HLS`, `SUCCEED`) |
| `result` / `code` | 숲 `result` | 1이면 성공, -1이면 실패 |
| | 치지직 `code` | HTTP 상태와 같은 숫자 |
| | 숲 `api-channel`의 `code` | `"CHA0002"` 같은 글자열, 오류일 때만 |
| 채팅의 시각 | 치지직 `playerMessageTime` | 영상 처음부터, 밀리초 |
| | 치지직 `messageTime` | 실제 시각, epoch 밀리초 |
| | 숲 `<t>` | **파일** 처음부터, 초 |
| | 숲 `startTime`, 치지직 `playerMessageTime`(쿼리) | 숲은 초, 치지직은 밀리초 |

## 이름은 다른데 뜻이 같은 것

| 뜻 | 치지직 | 숲 |
|---|---|---|
| 다시보기 번호 | `videoNo` | `title_no`(`api.m`, `chapi`, `sch`), `titleNo`(`api-channel`), `nTitleNo`(쿼리) |
| 다시보기라는 종류 | `videoType: "REPLAY"` | `file_type: "REVIEW"`, 경로의 `vod/review`, `szFileType=REVIEW` |
| 스트리머 아이디 | `channelId` | `bj_id`, `writer_id`, `user_id`, `userId`, 경로의 `{streamerId}`, 쿼리의 `bj`·`streamerId` |
| 스트리머 이름 | `channelName` | `writer_nick`, `user_nick`, `userNick` |
| 채널 | channel | station(방송국). 번호는 `station_no`, `stationNo`, `nStationNo` |
| 방송 한 번의 번호 | `liveId` | `broad_no`, `broadNo`, `bno`, `nBroadNo` |
| 방송 시작 | `liveOpenDate`(다시보기), `openDate`(라이브) | `broad_start`, `broadStart`, `file_start`(파일마다) |
| 올라온 시각 | `publishDate`, `publishDateAt` | `reg_date`, `regDate`, `write_timestamp`, `write_tm`의 뒤쪽 |
| 제목 | `videoTitle`, `liveTitle`, `clipTitle` | `title`, `title_name`, `titleName`, `broad_title` |
| 조회 수 | `readCount` | `view_cnt`, `count.read_cnt`, `count.vodReadCnt` |
| 지금 보는 사람 수 | `concurrentUserCount` | `total_view_cnt`(방송 목록) |
| 성인 제한 | `adult: true` | `grade: 19`, `broad_grade: "19"` |
| 로그인이 없어 못 봄 | `userAdultStatus: "NOT_LOGIN_USER"` | `adult_status: "notLogin"` |
| 썸네일 | `thumbnailImageUrl` | `thumb`, `ucc.thumb`, `thumbnail_path` |
| 클립이 나온 다시보기 | 클립 카드 `extraLinks[].link`의 `/video/{videoNo}` | `original_vod` |
| 그 다시보기에서의 초 | 같은 링크의 `currentTime`(초) | `clip_seek_time`(초, 원고 전체 기준), 주소에서는 `change_second` |
| 시청자 닉네임 | `nickname`, 후원 순위에서는 `nickName` | `<n>`, `<sn>`, `user_nick`(댓글) |
| 쪽 크기 | `size` | `perPage`(`api-channel`), `per_page`(`chapi`), `nListCnt`(`sch`) |
| 전체 쪽 수 | `totalPages` | `meta.totalPages`(`api-channel`), `meta.last_page`(`chapi`) |

## 넘기는 법

| 무엇 | 방식 | 끝 |
|---|---|---|
| 치지직 다시보기 채팅 | 응답의 `nextPlayerMessageTime`을 다음 `playerMessageTime`으로 | `nextPlayerMessageTime`이 `null` |
| 숲 다시보기 채팅 | 파일마다 `startTime`을 300초(`chat_duration`)씩 올린다 | 그 파일의 `duration`을 넘김. 중간의 404는 빈 구간 |
| 치지직 다시보기 목록 | `page`를 0부터 올린다 | `page == totalPages - 1` |
| 치지직 클립·방송 목록 | 응답의 `page.next`(`{clipUID}`, 인기순은 `readCount`도)를 키 그대로 쿼리에 넣는다. 다음 쪽은 그 클립 **뒤**부터 온다 | `page.next`가 `null` |
| 치지직 검색 | `offset`을 `size`만큼 올린다 | 받은 것이 `size`보다 적음 |
| 숲 다시보기 목록, 클립 목록 | `page`를 1부터 올린다 | `currentPage == totalPages` |

## 오류

라이브러리는 아래 셋을 서로 다른 오류로 알린다(#5, #6의 완료 조건).

| 통일된 이름 | 뜻 | 치지직 | 숲 |
|---|---|---|---|
| `VideoNotFound` | 없는 영상 | HTTP 404, `code: 404` | HTTP 200, `result: -1`, `data.code: -6221` |
| `ChatUnavailable` | 영상은 있는데 다시보기 채팅이 없음 | `videoChatEnabled: false`(채팅 응답은 빈 목록으로 온다) | `show_chat: "N"`(`files[].chat`도 없다) |
| `LoginRequired` | 로그인해야 볼 수 있음 | `userAdultStatus: "NOT_LOGIN_USER"` | `adult_status: "notLogin"` |

두 플랫폼 모두 성인 원고의 정보와 채팅은 로그인 없이 온다. 그래서 `LoginRequired`는 정보를 못 받았을 때가 아니라 `Video.login_required`가 참인 영상을 재생하려 할 때의 것이고, 채팅만 가져올 때는 내지 않아도 된다. 구독자 전용이나 유료 영상처럼 정보부터 막히는 경우는 보지 못했다.
