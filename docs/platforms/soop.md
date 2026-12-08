# 숲(SOOP) 내부 API

2026-12-08에 로그인 없이 확인한 것이다. 브라우저(agent-browser)로 돌며 녹화한 요청과 `curl`로 직접 부른 응답을 같이 봤다. 찾은 방법과 녹화 파일은 [README](README.md)에, 라이브러리가 쓸 이름은 [names.md](names.md)에 있다.

konuri가 쓰는 것은 [원고 정보](#원고-정보)와 [다시보기 채팅](#다시보기-채팅) 둘이다. 나머지는 보이는 만큼 적었다.

## 공통

숲은 API가 도메인마다 흩어져 있고, 도메인마다 응답 모양과 이름 짓는 법이 다르다.

| 도메인 | 무엇 | 응답 모양 | 이름 |
|---|---|---|---|
| `api.m.sooplive.com` | 원고 정보(모바일 API) | `{"result": 1, "data": {...}}` | `snake_case` |
| `videoimg.sooplive.com` | 다시보기 채팅, 썸네일 | XML | 한두 글자 태그 |
| `api-channel.sooplive.com` | 채널(방송국) 화면. 새 API | 본문이 바로 옴. 오류는 `{"code": "CHA0002", "message": …}` | `camelCase` |
| `chapi.sooplive.com` | 채널. 옛 API(지금도 답한다) | `{"data": [...], "meta": {...}, "links": {...}}` | `snake_case` |
| `stbbs.sooplive.com` | 다시보기 플레이어 옆 목록, 챕터, 댓글 | `{"result": 1, "message": …, "data": …}` | `snake_case` |
| `st.sooplive.com` | 방송국 상태 | `{"RESULT": 1, "DATA": {...}}` | 대문자 봉투, `snake_case` |
| `sch.sooplive.com` | 검색 | `{"RESULT": 1, "TOTAL_CNT": …, "DATA": [...]}` | 대문자 봉투, `snake_case`, 숫자도 글자열 |
| `live.sooplive.com` | 방송 목록(옛 API) | `{"total_cnt": "1540", "cnt": 60, "broad": [...]}` | `snake_case` |
| `api-live.sooplive.com` | 라이브 플레이어. 새 API | 본문이 녹화되지 않았다 | |
| `vod.sooplive.com`, `play.sooplive.com`, `www.sooplive.com` | 화면 | HTML | |

- 오류여도 HTTP 상태는 대개 200이다. 본문의 `result`나 `code`를 봐야 한다.
- `sooplive.co.kr`로 불러도 같은 답이 온다(`api.m`, `chapi`, `live`에서 확인). 응답 안의 주소만 `.co.kr`로 바뀐다. `.com`을 쓴다.
- 브라우저 `User-Agent`와 `Referer`가 없어도 답한다. 웹은 `Referer: https://vod.sooplive.com/player/{번호}`를 보낸다.
- 아래에 적은 것은 모두 로그인 없이 된다. 로그인 쿠키를 넣었을 때의 응답은 확인하지 않았다.
- 날짜 글자열은 한국 시각 `YYYY-MM-DD HH:MM:SS`. `write_timestamp`는 epoch **초**.

같은 것을 가리키는 이름이 도메인마다 다르다. [names.md](names.md)에 표가 있다. 숲의 말로 다시보기는 `REVIEW`, 다시보기 번호는 `title_no`, 채널은 "방송국"(`station`), 스트리머 아이디는 `bj_id`·`user_id`다.

## 원고 정보

`POST https://api.m.sooplive.com/station/video/a/view`

본문은 폼(`application/x-www-form-urlencoded`): `nTitleNo={title_no}&nApiLevel=11&nPlaylistIdx=0`

| 파라미터 | 뜻 |
|---|---|
| `nTitleNo` | 다시보기 번호. 주소 `vod.sooplive.com/player/{title_no}`에 있는 것 |
| `nApiLevel` | 웹은 11을 보낸다. 10을 넣거나 빼도 konuri가 쓰는 필드는 똑같이 온다 |
| `nPlaylistIdx` | 재생 목록 안의 순서. 0 |

`GET`으로 부르면 "없는 VOD" 오류가 온다.

`data`의 주요 필드(전부 100개쯤 된다):

| 필드 | 예 | 뜻 |
|---|---|---|
| `title_no` | `214664709` | 다시보기 번호 |
| `title`, `full_title` | `"템빨 하스터 서버"` | 제목 |
| `bj_id`, `writer_id`, `writer_nick` | `"ioioiobb"`, `"ioioiobb"`, `"정윤종.."` | 스트리머 아이디와 닉네임. 다시보기에서는 `bj_id`와 `writer_id`가 같다(시청자가 만든 클립이면 `writer_id`가 만든 사람) |
| `station_no`, `broad_no` | `5012340`, `299133795` | 방송국 번호, 방송 번호 |
| `broad_start` | `"2026-12-07 08:10:49"` | 방송 시작 |
| `write_tm` | `"2026-12-07 08:10:49 ~ 2026-12-07 19:02:17"` | 방송 시작 ~ 끝 |
| `write_timestamp` | `1796637737` | 다시보기가 올라온 시각(= `write_tm`의 뒤쪽), epoch 초 |
| `total_file_duration` | `39083490` | 전체 길이, **밀리초** |
| `file_type` | `"REVIEW"` | 다시보기. 클립은 `"CLIP"` |
| `files` | 아래 | 원고를 이루는 파일들 |
| `chat_duration` | `300` | 채팅 한 구간의 길이(초) |
| `show_chat` | `"Y"` | 채팅을 보여 주는지 |
| `grade`, `adult_status` | `0`, `"pass"` | 연령 등급(성인은 19), 볼 수 있는지. 성인 원고를 로그인 없이 부르면 `19`, `"notLogin"` |
| `category`, `cate_name`, `category_name` | `"00320000"`, `"템빨: 오버기어드"`, `"Mobile Games > TEMPPAL: OVERGEARED"` | 카테고리 번호, 이름, 영어 경로 |
| `thumb`, `view_cnt`, `hash_tags` | | 썸네일, 조회 수, 태그 |
| `auto_delete_date`, `permanence` | `"2027-03-07 19:02:17"`, `"Y"` | 지워질 날짜 |
| `is_public`, `is_paid`, `is_ppv`, `subscribed_view`, `auth_no` | | 공개·유료·구독자 전용 여부, 보기 권한 번호 |

### 원고 하나가 파일 여러 개다

방송이 길거나 끊겼다 이어지면 `files`에 파일이 여러 개 온다. 녹화한 원고는 다섯 개다(72초, 5시간, 2시간 34분, 12초, 3시간 16분). 영상도 채팅도 파일마다 따로다.

| `files[]`의 필드 | 예 | 뜻 |
|---|---|---|
| `file_order` | `2` | 순서. 1부터. 빠진 번호가 있을 수 있다(성인 원고에서 1, 2, 4를 봤다) |
| `duration` | `18002382` | 이 파일의 길이, **밀리초** |
| `file_info_key` | `"20261207_B5AFADFC_299133795_2"` | 파일 키. `날짜_8자_방송번호_순서` |
| `chat` | `"https://videoimg.sooplive.com/php/ChatLoadSplit.php?rowKey=20261207_B5AFADFC_299133795_2_c"` | 이 파일의 채팅 주소. `startTime`만 붙이면 된다 |
| `file_start` | `"2026-12-07 08:12:03"` | 이 파일이 시작한 실제 시각 |
| `file`, `quality_files`, `quality_info` | `…/REGL_B5AFADFC_299133795_2.smil/manifest.m3u8?…` | 재생 주소(HLS). yt-dlp가 쓴다 |
| `snapshot` | `…/SnapshotLoad.php?rowKey=…_t&column=` | 미리보기 그림 |

원고의 재생 시각은 앞 파일들의 `duration`을 더한 것에 그 파일 안의 시각을 더해 구한다. 파일들의 `duration` 합은 `total_file_duration`과 같다(녹화한 원고에서 39,083,490).

경우마다:

| 경우 | 응답 | 녹화 응답 |
|---|---|---|
| 보통 | `result: 1` | `view.json` |
| 없는 원고 | HTTP 200, `{"result": -1, "data": {"code": -6221, "message": "This VOD does not exist."}}` | `view-missing.json` |
| 성인 원고, 로그인 없이 | `result: 1`, `grade: 19`, `adult_status: "notLogin"`. `files`와 채팅 주소는 그대로 온다 | `view-adult-logged-out.json` |

성인 원고도 정보와 채팅은 로그인 없이 온다. 재생 주소가 실제로 열리는지는 확인하지 않았다(yt-dlp는 성인 원고에 로그인이 필요하다고 한다).

## 다시보기 채팅

`GET https://videoimg.sooplive.com/php/ChatLoadSplit.php?rowKey={file_info_key}_c&startTime={초}`

### `rowKey`를 얻는 법

`rowKey`는 원고 정보의 `files[].file_info_key` 뒤에 `_c`를 붙인 것이다. `files[].chat`에는 `rowKey`까지 든 주소가 그대로 온다. 두 가지를 다 확인했다: 웹 플레이어가 실제로 보낸 요청의 `rowKey`가 `file_info_key + "_c"`였고, 그렇게 만든 주소를 `curl`로 불러 채팅을 받았다.

라이브러리는 `rowKey`를 만들지 말고 `files[].chat`을 그대로 쓰는 편이 낫다. 클립은 채팅 주소의 모양이 다르기 때문이다(아래 "클립").

같은 키에 다른 꼬리를 붙이면 다른 것이 된다: `_r`은 목록 썸네일(`SnapshotLoad.php?rowKey=…_r`), `_t`는 미리보기 그림.

### 넘기는 법

| 파라미터 | 뜻 |
|---|---|
| `rowKey` | 파일 하나의 채팅. 원고 전체가 아니다 |
| `startTime` | **그 파일 안의** 시각(초). 여기서부터 300초(`chat_duration`) 동안의 채팅을 준다. 빼면 404 |

파일마다 `startTime=0, 300, 600, …`으로 그 파일의 `duration`까지 부른다. 300의 배수가 아니어도 된다(`startTime=150`은 150~450초를 준다). 웹 플레이어도 그렇게 부른다(1000초로 건너뛰니 `startTime=900`).

| 경우 | 응답 |
|---|---|
| 채팅이 있는 구간 | HTTP 200, XML |
| 채팅이 없는 구간, 파일 길이를 넘긴 `startTime` | HTTP 404, 빈 본문. 오류가 아니라 "이 구간에는 없음"으로 다뤄야 한다(5시간 0분 2초짜리 파일에서 `startTime=18000`이 404) |
| 없는 `rowKey` | HTTP 500, 빈 본문 |

채팅이 아예 없는 원고가 어떻게 오는지는 보지 못했다(`show_chat`이 `"N"`일 것으로 짐작만 한다).

### 응답

```xml
<?xml version="1.0" encoding="utf-8"?>
<root><version>1.1.0</version>
<chat><m><![CDATA[hihi]]></m><u>viewer7</u><n><![CDATA[시청자8]]></n><t>15.325</t>…</chat>
<ogq>…</ogq>
<balloon>…</balloon>
</root>
```

`root` 아래에 종류마다 다른 태그가 시각 순서로 섞여 온다. 6개 구간 1,100여 개에서 본 것은 셋이다.

| 태그 | 무엇 | 안의 태그 |
|---|---|---|
| `chat` | 채팅 | `m` 내용, `u` 시청자 아이디, `n` 닉네임, `t` 시각 |
| `ogq` | 이모티콘(OGQ 스티커) | `s` 시청자 아이디, `sn` 닉네임, `m` 같이 쓴 글(비어 있기도), `gid`·`sid`·`e` 스티커 묶음·번호·확장자, `t` 시각 |
| `balloon` | 별풍선 | `u` 시청자 아이디, `n` 닉네임, `c` 개수, `bj` 받은 스트리머, `t` 시각 |

- `t`는 **그 파일 안의** 시각, **초**(소수 셋째 자리까지). 원고의 재생 시각으로 바꾸려면 앞 파일들의 `duration`을 더한다.
- `u`와 `s`는 아이디 뒤에 `(2)`, `(3)`이 붙기도 한다(같은 사람이 여러 창으로 들어온 것). 사람을 구분하려면 괄호 앞까지만 쓴다.
- `m` 안의 `/응원3_s/` 같은 것은 기본 이모티콘이다.
- 그 밖의 태그(`c`, `mt`, `l`, `p`, `p2`, `fw`, `nf`, `nd`, `acfw`, `pn`, `tlk`, `ext`)는 글자색, 팬클럽·구독 표시 같은 것으로 보이는데 뜻을 확인하지 않았다.
- 실제로 친 시각은 응답에 없다. 필요하면 `file_start`에 `t`를 더한다.

녹화 응답: `chat-1-0.xml`(파일 1, 0초부터), `chat-2-0.xml`, `chat-2-300.xml`(파일 2의 이어지는 두 구간).

## 채널 정보

`GET https://api-channel.sooplive.com/v1.1/channel/{streamerId}/station`(녹화 응답 `station.json`)

`station`: `stationNo`, `userId`, `userNick`, `stationName`, `stationTitle`, `broadStart`(마지막 방송 시작), `totalBroadTime`, `grade`, `joinTime`, `profileImage`. 그 밖에 `display`(소개 글), `badges`(파트너·베스트), `medals`, `upd.fanCnt`(애청자 수), `subscription.totalCnt`, `link`.

같이 부르는 것:

| 엔드포인트 | 내용 |
|---|---|
| `GET api-channel.sooplive.com/v1.1/channel/{streamerId}/menu` | 게시판 목록 |
| `GET api-channel.sooplive.com/v1.1/channel/{streamerId}/home/section`, `/home/section/broad`, `/vod`, `/post` | 채널 홈에 띄울 것(방송 중인지, 최근 다시보기, 글) |
| `POST st.sooplive.com/api/get_station_status.php` | 방송국 상태. `fan_cnt`, `total_view_cnt`, `broad_start` 등 |
| `GET chapi.sooplive.com/api/{streamerId}/station` | 옛 API. 같은 내용이 `snake_case`로 온다 |

## 다시보기 목록

`GET https://api-channel.sooplive.com/v1.3/channel/{streamerId}/vod/review?startDate=&endDate=&keyword=&orderBy=reg_date&perPage=60&page=1&field=title,contents,user_nick,user_id`(녹화 응답 `vods-review.json`)

| 파라미터 | 뜻 |
|---|---|
| `page` | 쪽 번호, **1부터** |
| `perPage` | 한 쪽 크기. 20과 60은 되고 3은 `CHA0002` 오류가 났다. 되는 값이 정해져 있는 듯하다 |
| `orderBy` | `reg_date`(최신순) |
| `startDate`, `endDate`, `keyword`, `field` | 기간과 검색어. 웹은 비워 보낸다 |

경로의 `review` 자리에 `clip`(클립), `all/streamer`(스트리머가 올린 전부)를 넣는다.

응답: `{contents: [...], meta: {totalItems, itemCount, itemsPerPage, totalPages, currentPage}, autoDelVods: []}`. `currentPage`가 `totalPages`면 끝이다.

항목: `titleNo`, `titleName`, `userId`, `userNick`, `stationNo`, `regDate`, `ucc.totalFileDuration`(밀리초), `ucc.fileType`, `ucc.grade`, `ucc.thumb`, `ucc.categoryTags`, `count.readCnt`, `count.vodReadCnt`. 채팅 키(`file_info_key`)는 목록에 없다. 썸네일 주소에 `rowKey=…_r`이 보이지만 여러 파일 중 하나의 것이라 채팅을 받는 데 쓸 수 없다.

옛 API `GET chapi.sooplive.com/api/{streamerId}/vods/review?page=1`도 답한다. 같은 내용이 `snake_case`(`title_no`, `title_name`, `ucc.total_file_duration`)로 오고, 쪽 정보는 `meta.current_page`, `meta.last_page`, `links.next`에 있다. `per_page`를 넣어도 20개씩 온다.

## 클립과 플레이어 옆 목록

| 엔드포인트 | 내용 |
|---|---|
| 원고 정보와 같은 `view` | 클립도 주소가 `vod.sooplive.com/player/{title_no}`이고 같은 API로 받는다. `file_type: "CLIP"`, 파일은 하나. `files[0].chat`이 `ChatLoadSplit.php`가 아니라 `vod-normal-kr-cdn-z01.sooplive.com/clip/…_c.xml?type=clip`(통째로 든 XML)이다. **클립이 나온 다시보기와 초가 같은 응답에 있다.** 아래(녹화 응답 `view-clip.json`) |
| `GET stbbs.sooplive.com/api/chapter/Controllers/ChapterListController.php?nTitleNo={title_no}&szFileType=REVIEW` | 챕터. `data`는 방송 제목이 바뀐 시각(`{title, time_sec, time_stamp}`), `data_ai`는 숲이 AI로 뽑은 주제 목록. konuri의 주제 찾기에 참고가 될 수 있다 |
| `POST stbbs.sooplive.com/api/get_vod_list.php` | 플레이어 옆 목록(`title_playlist`, `title_recommend`) |
| `POST stbbs.sooplive.com/api/bbs_memo_action.php` | 다시보기 댓글(시청자 닉네임이 들어 있다) |
| `POST item.m.sooplive.com/api/vod/starballoon/a/top` | 별풍선 순위 |

### 클립이 나온 다시보기와 초

클립의 원고 정보(`view`)에 있다(확인했다). 화면의 "Full 영상" 버튼이 `vod.sooplive.com/player/{original_vod}?change_second={clip_seek_time}`으로 간다.

| 필드 | 예 | 뜻 |
|---|---|---|
| `original_vod` | `214382727` | 클립이 나온 다시보기의 `title_no`(숫자). 다시보기가 아직 없으면 `null` |
| `clip_seek_time` | `27761` | 그 다시보기에서의 **초**. 파일 하나가 아니라 **원고 전체**에서 센다(예의 값은 첫 파일 17,998초를 넘어 둘째 파일 안이다). 없으면 `null` |
| `original_clip_scheme` | `"sooplive://player/video?title_no=214382727&…&changeSecond=27761"` | 앱용 링크. 같은 번호와 초가 들어 있다 |
| `clip_type` | `"live_user"` | 시청자가 방송 중에 만든 클립. 다른 값은 보지 못했다 |
| `copyright_id`, `copyright_nickname` | `"ioioiobb"` | 스트리머. 클립에서는 `bj_id`, `writer_id`, `writer_nick`이 **클립을 만든 시청자**다 |
| `files[0].file_start`, `write_tm` | `"2026-12-04 15:39:34"` | 클립을 **만든** 시각. 클립이 시작한 시각이 아니다 |

- 그날 만든 클립 셋(다시보기가 아직 없다)은 `original_vod`, `clip_seek_time`, `original_clip_scheme`이 모두 `null`이었다. 며칠 지난 클립 여섯은 모두 채워져 있었다.
- `clip_seek_time`은 클립이 시작하는 곳으로 보인다. 클립 여섯 개에서 `file_start`를 원본 다시보기의 시간으로 옮긴 값에서 `clip_seek_time`을 빼면 늘 클립 길이보다 컸다(길이 122초에 142초, 100초에 109초, 300초에 602초). 화면을 나란히 놓고 견줘 보지는 않았다.
- `vod_seek_time`은 이것이 아니다(늘 0이었다). `POST api.m.sooplive.com/station/video/a/originalVodInfo`(`nTitleNo`)도 플레이어가 부르지만 클립에서는 `original_vod: null`이 왔다(`catch_seek_time`은 캐치용이다).
| `GET sch.sooplive.com/api.php?m=vodSearch&v=1.0&szOrder=score&szKeyword=…&nPageNo=1&nListCnt=20&szFileType=REVIEW` | 다시보기 검색. `curl`로 확인했다. 항목에 `ai_chapters`가 들어 있다 |

## 라이브

| 엔드포인트 | 내용 |
|---|---|
| `GET live.sooplive.com/api/main_broad_list_api.php?selectType=action&selectValue=all&orderType=view_cnt&pageNo=1&lang=ko_KR` | 방송 목록. `broad[]`에 `broad_no`, `user_id`, `user_nick`, `broad_title`, `broad_start`, `broad_grade`(성인 19), `total_view_cnt`. 60개씩, `pageNo`로 넘긴다 |
| `GET api-live.sooplive.com/api/v1/live/player-view?streamerId={streamerId}&broadNo={broad_no}&type=live&…` | 라이브 플레이어 정보(본문은 녹화되지 않았다) |
| `GET api-live.sooplive.com/api/v1/live/player-relation-list?bj={streamerId}&bno={broad_no}&…`, `/player-top-broad-list?type=live` | 옆에 띄울 방송들 |

라이브 주소는 `play.sooplive.com/{streamerId}`이고 `play.sooplive.com/{streamerId}/{broad_no}`로 넘어간다. 라이브 채팅은 웹소켓으로 오고 HAR에 담기지 않아 적지 못했다.

## 그 밖에 본 것

화면이 부르지만 konuri와 멀어 이름만 적는다: `afevent2.sooplive.com/api/get_private_info.php`(내 로그인 상태), `st.sooplive.com/api/emoticons.php`, `live.sooplive.com/api/signature_emoticon_api.php`, `api-live.sooplive.com/api/v1/live/ad-info`, `/geoblock-list`, `/myplus-…`, `vod.sooplive.com/api/editangle_api.php`, `stbbs.sooplive.com/api/video/get_gift_info.php`, `set_video_log.php`·`set_status_log.php`·`eventapi.sooplive.com/set_log_api.php`·`analysis.sooplive.com/_au.php`·`sdelog.sooplive.com`(시청 기록과 통계), `deapi.sooplive.com`·`reqde.sooplive.com`(추천과 광고).
