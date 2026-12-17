# Hướng dẫn Hands-On trên AWS Management Console: Video on Demand on AWS

Tài liệu hướng dẫn từng bước (**Step-by-Step**) để tự triển khai thủ công trên **AWS Management Console** toàn bộ kiến trúc tham chiếu [**Video on Demand on AWS**](https://docs.aws.amazon.com/solutions/latest/video-on-demand-on-aws/solution-overview.html), kèm giải thích kỹ thuật, các lưu ý bảo mật (`aws-media-services` best practices) và mẹo bảo vệ **\$104 credit** trong môi trường `dev`. *(Xem thêm tổng quan dự án tại [README.md](../README.md) và trình mô phỏng luồng trực quan tại [vod-workflow-simulator.html](./vod-workflow-simulator.html)).*

---

## Thông tin môi trường & Quy tắc an toàn trước khi bắt đầu

- **Project ID:** `<PROJECT_ID>` (12 chữ số)
- **Selected Region:** **`ap-southeast-1` (Asia Pacific - Singapore)**
  > Luôn kiểm tra góc trên bên phải AWS Management Console đang chọn **`Asia Pacific (Singapore) ap-southeast-1`** cho mọi dịch vụ Regional (S3, MediaConvert, DynamoDB, Lambda, Step Functions, EventBridge, SNS, SQS, MediaPackage VOD). Riêng **CloudFront** và **IAM** là dịch vụ Global.
- **Prefix đặt tên tài nguyên:** `vod-dev`
- **Checklist tiết kiệm credit khi thực hành (`dev`):**
  - Chỉ dùng **video test ngắn 10–20 giây**, tên file viết thường và **không có khoảng trắng** (ví dụ: `sample.mp4`).
  - Giữ **`AcceleratedTranscoding = DISABLED`** (tránh tốn gấp 2–4x phí transcode).
  - Giữ **`ArchiveSource = DISABLED`** khi mới test (tránh phí lưu trữ tối thiểu 90–180 ngày của Glacier / Deep Archive).
  - Giữ **`EnableMediaPackage = false`** ở Chặng 1–3; chỉ bật test ở Chặng 4 rồi dọn ngay khi xong.
  - Không dùng `*FullAccess` IAM policy, không mở public S3 bucket.

---

## Tiến độ triển khai thực tế (Live Audit Sync: 2026-12-17)

| Chặng / Bước | Trạng thái | Tài nguyên thực tế đã tạo & xác thực trên AWS (`<PROJECT_ID>`) |
|---|---|---|
| **Bước 1:** Tạo 2 S3 Buckets (`ap-southeast-1`) | ✅ Hoàn tất | `vod-dev-source-<PROJECT_ID>`, `vod-dev-destination-<PROJECT_ID>` (`General purpose`, `BucketOwnerEnforced`, 4/4 Block Public Access, `SSE-S3` + Bucket Key, chặn `SSE-C`, chưa tạo Lifecycle rules) |
| **Bước 2.1:** Response Headers Policy | ✅ Hoàn tất | `vod-dev-cors-security-headers` (ID: `<RESPONSE_HEADERS_POLICY_ID>`, `Allow-Headers: Range, Origin, Authorization`, `OriginOverride: true` + 4 Security headers `Override: true`) |
| **Bước 2.2:** CloudFront Distribution & OAC | ✅ Hoàn tất | Distribution **`<CLOUDFRONT_DIST_ID>`** (`vod-dev-cdn`), Domain: `https://<CLOUDFRONT_DOMAIN>`, OAC: `<CLOUDFRONT_OAC_ID>` (`s3`, `sigv4`, `always`), `Pay-as-you-go`, `PriceClass_All`, `http2`, IPv6, WAF tắt trong `dev`, `Deployed` |
| **Bước 2.3:** Cache Behaviors (`*.m3u8`, `*.mpd`) | ✅ Hoàn tất | `0: *.m3u8` (`Compress: true`), `1: *.mpd` (`Compress: true`), `2: Default (*)` (`Compress: false`) — đồng nhất `redirect-to-https`, `GET, HEAD, OPTIONS`, `Managed-CachingOptimized`, `vod-dev-cors-security-headers` |
| **Bước 2.4:** Destination S3 Bucket Policy | ✅ Hoàn tất | `PolicyForCloudFrontPrivateContent` chỉ cấp `s3:GetObject` cho `cloudfront.amazonaws.com` khóa `ArnLike` `AWS:SourceArn` vào `<CLOUDFRONT_DIST_ID>` (`0` notifications trên Destination bucket; Source bucket không có Bucket Policy) |
| **Bước 3:** MediaConvert Role & Job Templates | ✅ Hoàn tất | Role `vod-dev-mediaconvert-role` (`0` managed policies, inline `vod-dev-mediaconvert-s3-policy`, Trust + `sts:TagSession` + `SourceAccount`/`SourceArn` `queues/Default`); 3 Templates (`vod-dev-720p-hls` 4 rungs, `vod-dev-1080p-hls` 5 rungs, `vod-dev-2160p-hls` 6 rungs — tổng 15/15 rungs chuẩn `ZEROBASED`, `Acceleration: DISABLED`, HLS `6s`, `H.264 High + CABAC`, `QVBR`, `GOP = 2s`, `AAC 48kHz`) |
| **Bước 4:** Checkpoint 1 (Test Transcode) | ✅ Hoàn tất | Job `<TEST_JOB_ID>` (`vod-dev-720p-hls`) `COMPLETE` trong `6s`; `17` objects dưới `test-01/` (`sample.m3u8` + 4 variant playlists + 12 segments `.ts`), live playback `HTTP 200 OK` tại `https://<CLOUDFRONT_DOMAIN>/test-01/sample.m3u8` |
| **Bước 5–6 (Chặng 2):** DynamoDB, SNS Topics, SQS Queues | ✅ Hoàn tất | DynamoDB `vod-dev-jobs` (`ACTIVE`, `PAY_PER_REQUEST`, PK `guid`, AWS-owned key, PITR & DeletionProtection tắt trong `dev`, `0` GSI); 3 Standard SNS topics (`1` email `Confirmed`/topic, `SourceAccount` policy); SQS `vod-dev-output` (`20s` long polling, `SSE-SQS`, DLQ `vod-dev-output-dlq`, `maxReceiveCount: 3`) |
| **Bước 7.1 (Chặng 2):** Build & Upload MediaInfo Layer | ✅ Hoàn tất | `vod-dev-mediainfo-layer:1` (`arn:aws:lambda:ap-southeast-1:<PROJECT_ID>:layer:vod-dev-mediainfo-layer:1`, `x86_64`, `python3.12`, `4,193,927` bytes — khớp 100% SHA-256 với `layers/mediainfo/mediainfo-layer.zip`, gắn riêng cho `vod-dev-mediainfo`) |
| **Bước 7.2 (Chặng 2):** Lambda Functions & IAM Roles | ✅ Hoàn tất | Đủ 14/14 Lambda (`Active`, `python3.12`, `x86_64`, khớp 100% byte-for-byte với `lambdas/*/lambda_function.py`, Lambda `Timeout` < SFN `TimeoutSeconds`) + 14 IAM Roles Least-Privilege (`0` managed policies, `iam:PassRole` khóa chặt `iam:PassedToService`); Checkpoint 2 passed (`input-validate`, `mediainfo`, `profiler`) |
| **Bước 8.1 (Chặng 3):** Tạo 3 SFN IAM Roles & ASL Definitions | ✅ Hoàn tất | 3 Roles tạo qua CLI (`vod-dev-ingest-sfn-role` → 6 Lambdas, `vod-dev-processing-sfn-role` → 4 Lambdas, `vod-dev-publishing-sfn-role` → 7 Lambdas; `0` managed policies, khóa `SourceAccount`/`SourceArn`); 3 files `.asl.json` (`JSONata`) trong `stepfunctions/` validate `OK` |
| **Bước 8.2 (Chặng 3):** Tạo 3 Step Functions State Machines | ✅ Hoàn tất | Đã tạo đủ 3 State Machines (`vod-dev-ingest` 8 states, `vod-dev-processing` 12 states, `vod-dev-publishing` 13 states — `ACTIVE`, `STANDARD`, `JSONata`, Logging `OFF`, khớp 100% ASL JSON với `stepfunctions/*.asl.json`) |
| **Bước 9.1 (Chặng 3):** S3 Event Notifications | ✅ Hoàn tất | Đã gắn đủ 5 rules `s3:ObjectCreated:*` trên `vod-dev-source-<PROJECT_ID>` (`vod-dev-ingest-mp4`, `vod-dev-ingest-mov`, `vod-dev-ingest-m4v`, `vod-dev-ingest-mpg`, `vod-dev-ingest-m2ts` → `vod-dev-step-functions-trigger`) + Resource-based Policy cho `s3.amazonaws.com` (`SourceAccount` + `SourceArn`) |
| **Bước 9.2 (Chặng 3):** Amazon EventBridge Rules | ✅ Hoàn tất | Đã tạo và `ENABLED` đủ 2 rules trên `default` event bus (`vod-dev-mediaconvert-complete` → `vod-dev-publish-trigger`, `vod-dev-mediaconvert-error` → `vod-dev-error-handler`), ủy quyền qua 2 EventBridge Target IAM Execution Roles riêng biệt (`service-role/Amazon_EventBridge_Invoke_Lambda_*`, khóa `SourceAccount` + `SourceArn`) |
| **Bước 10 (Chặng 3):** Checkpoint 3 (Test End-to-End) | ⬜ Bước tiếp theo | DynamoDB `vod-dev-jobs` (`0` items), 3 State Machines (`0` executions), SQS `vod-dev-output` (`0` messages) — toàn bộ chuỗi tự động 1 → 9.2 đã nối thông, sẵn sàng upload video test |
| **Bước 11–12 (Chặng 4):** MediaPackage VOD & Terraform IaC | ⬜ Chưa làm | MediaPackage VOD (`0` Packaging Groups / Assets), Secrets Manager (`0` secrets), S3 Lifecycle (`0` rules), Terraform IaC (chưa có `infra/`) |

---

## CHẶNG 1: Nền tảng Lưu trữ, CDN & Transcode (MVP chạy thử được ngay)

Mục tiêu: Upload video ngắn lên S3 → Transcode thủ công bằng MediaConvert → Phát trực tiếp qua CloudFront OAC.

### Bước 1: Tạo 2 Amazon S3 Buckets (Source & Destination) ✅

**Vì sao tách 2 buckets?**
- Tránh lỗi vòng lặp đệ quy vô tận (nếu dùng chung 1 bucket mà quên lọc prefix/suffix, file output của MediaConvert ghi ra sẽ kích hoạt lại S3 Event → gọi Lambda → tạo tiếp job liên tục).
- Tách bạch quyền IAM: MediaConvert chỉ **đọc** Source bucket và **ghi** Destination bucket; Destination bucket đóng kín public và chỉ cấp quyền đọc cho CloudFront OAC.

**Thao tác trên AWS Console → S3 → Create bucket:**

#### 1.1. Tạo Source Bucket (`vod-dev-source-<PROJECT_ID>`)
- **AWS Region:** `Asia Pacific (Singapore) ap-southeast-1`
- **Bucket type:** **`General purpose`** *(Không dùng `Directory` vì Directory bucket không hỗ trợ S3 Event Notifications, Object Tags, Lifecycle Glacier và Versioning)*
- **Bucket name:** `vod-dev-source-<PROJECT_ID>` *(nếu bị trùng tên toàn cầu, đổi hậu tố vd `-ap1`)*
- **Object Ownership:** **`ACLs disabled (recommended)`** *(bắt buộc cho mô hình phân quyền hiện đại và OAC)*
- **Block Public Access settings:** Tick **`Block all public access`**
- **Bucket Versioning:** `Disable` *(môi trường dev tắt để tiết kiệm dung lượng; môi trường prod khuyến nghị **Enable** trên Source bucket để phòng ghi đè nhầm)*
- **Default encryption:**
  - Chọn **`Server-side encryption with Amazon S3 managed keys (SSE-S3)`** *(miễn phí cho dev; prod khuyến nghị **SSE-KMS** để có audit trail qua CloudTrail)*
  - **Bucket Key:** `Enable`
- **Advanced settings → Object Lock:** **`Disable`** *(không bật trong dev để tránh bị khóa không xóa được object/bucket)*
- **Tags (tùy chọn):** `Project = vod-dev`, `Environment = dev`
- Bấm **Create bucket**.

#### 1.2. Tạo Destination Bucket (`vod-dev-destination-<PROJECT_ID>`)
Tạo bucket thứ 2 với cấu hình tương tự:
- **AWS Region:** `Asia Pacific (Singapore) ap-southeast-1`
- **Bucket type:** **`General purpose`**
- **Bucket name:** `vod-dev-destination-<PROJECT_ID>`
- **Object Ownership:** **`ACLs disabled (recommended)`**
- **Block Public Access:** Tick **`Block all public access`** *(đóng public hoàn toàn; CloudFront sẽ đọc qua OAC)*
- **Bucket Versioning:** `Disable`
- **Default encryption:** `SSE-S3` + **Bucket Key:** `Enable`
- **Object Lock:** `Disable`
- **Tags:** `Project = vod-dev`, `Environment = dev`
- Bấm **Create bucket**.

> **Ghi chú Live Audit (S3 Hygiene & `prod` Hardening):** Cả 2 buckets trên AWS đã bật sẵn chặn `BlockedEncryptionTypes: ["SSE-C"]` và hiện chưa gắn Lifecycle configuration (khớp trạng thái tắt `ArchiveSource` trong `dev`). Có thể thêm một Lifecycle rule `AbortIncompleteMultipartUpload` (`7` ngày — miễn phí) trên cả 2 buckets để tự dọn các phần multipart mồ côi khi upload file lớn. Khi lên `prod`, nên bổ sung statement `Deny` yêu cầu HTTPS (`"aws:SecureTransport": "false"`), bật Versioning trên Source bucket, SSE-KMS và Server Access Logging / CloudTrail data events.

---

### Bước 2: Tạo CloudFront Distribution + OAC + CORS + Cache Behaviors ✅

**Vì sao tạo CloudFront sớm?** CloudFront mất vài phút để đồng bộ toàn cầu, và bạn cần gắn **CORS Response Headers Policy** + **tách Cache Behavior** giữa manifest (`.m3u8`/`.mpd`) và segments (`.ts`/`.m4s`/`.cmfv`) theo chuẩn AWS Media Services.

#### 2.1. Tạo Response Headers Policy (CORS + Security Headers) ✅
1. Vào **CloudFront** → menu trái chọn **Policies** → tab **Response headers** → **Create response headers policy**.
2. **Name:** `vod-dev-cors-security-headers` *(ID đã tạo: `<RESPONSE_HEADERS_POLICY_ID>`)*
3. **Cross-origin resource sharing (CORS):** bật **`Configure CORS`**:
   - **Access-Control-Allow-Origin:** `All origins (*)` *(lúc prod giới hạn đúng domain web của bạn)*
   - **Access-Control-Allow-Methods:** `GET`, `HEAD`, `OPTIONS`
   - **Access-Control-Allow-Headers:** `Range`, `Origin`, `Authorization` *(khuyến nghị chặt chẽ hơn `All headers (*)`, đủ cho HLS/DASH player tua video qua `Range`)*
   - **Access-Control-Expose-Headers:** `All headers (*)` | **Access-Control-Max-Age:** `600`
   - **Origin override:** **`Yes`** *(đảm bảo CloudFront luôn trả CORS header bất kể S3 origin)*
4. **Security headers:**
   - `Strict-Transport-Security`: `31536000` seconds (`Override: Yes`)
   - `X-Content-Type-Options`: `nosniff` (`Override: Yes`)
   - `X-Frame-Options`: `DENY` (`Override: Yes`)
   - `Referrer-Policy`: `strict-origin-when-cross-origin` (`Override: Yes`)
5. Bấm **Create**.

#### 2.2. Tạo CloudFront Distribution & OAC (Giao diện Console `v4` Wizard) ✅
Vào **CloudFront** → **Distributions** → **Create distribution** và đi qua các bước wizard:

1. **`Choose a plan` (nếu hiển thị):**
   - Chọn **`Pay as you go`** *(lưu ý: không chọn gói Flat-rate `Free` (\$0/tháng) hay `Pro` (\$15/tháng) vì 2 gói này **không hỗ trợ Custom response header rules** nên không gắn được `vod-dev-cors-security-headers`, bắt buộc gắn WAF và không xóa thẳng Distribution khi chưa hủy gói; trong khi `Pay as you go` vẫn hưởng Always Free Tier 1 TB/tháng. Nếu muốn dùng gói `Free` để khóa cứng chi phí \$0 thì ở bước sau cần thay bằng AWS Managed Policy `CORS-with-preflight-and-SecurityHeadersPolicy`)*.
2. **`Get started`:**
   - **Distribution name:** `vod-dev-cdn` *(lưu thành tag `Name`)*
   - **Description (tùy chọn):** `VOD dev distribution`
   - **Distribution type:** **`Single website or app`** *(Standard distribution; không chọn `Multi-tenant architecture`)*
   - **Custom domain / Domain setup:** Bỏ qua / để trống *(dùng domain mặc định `*.cloudfront.net` để test)* → bấm **Next**.
3. **`Specify origin`:**
   - **Origin type:** **`Amazon S3`**
   - **Origin:** `vod-dev-destination-<PROJECT_ID>.s3.ap-southeast-1.amazonaws.com` *(chọn standard bucket origin, không dùng S3 static website endpoint)*
   - **Origin path:** để trống
   - **Settings:**
     - Tick **`Allow private S3 bucket access to CloudFront - Recommended`** *(CloudFront tự tạo OAC và tự động cập nhật luôn S3 Bucket Policy cho `vod-dev-destination-<PROJECT_ID>`)*
     - **Origin settings:** **`Use recommended origin settings`** *(tắt Origin Shield = `No`, 3 connection attempts)*
     - **Cache settings:** **`Use recommended cache settings tailored to serving S3 content`** *(sau khi tạo xong sẽ tinh chỉnh chi tiết trong tab `Behaviors`)* → bấm **Next**.
4. **`Enable security` (WAF):**
   - Chọn **`Do not enable security protections`** *(tránh phí Web ACL cố định ~\$14/tháng trong `dev`; vẫn có sẵn AWS Shield Standard L3/L4 miễn phí. Khi lên `prod` khuyến nghị bật WAF + rate-based rules)* → bấm **Next**.
5. **`Review and create`:**
   - Xác nhận `Billing: Pay-as-you-go`, `Grant CloudFront access to origin: Yes`, `Security protections: None` → bấm **Create distribution**.
6. **Tinh chỉnh ngay sau khi tạo (trong Distribution vừa tạo — `<CLOUDFRONT_DIST_ID>`):**
   - **Tab `General` → `Settings` → `Edit`:** Đặt **Price class** là **`Use all edge locations`** (`PriceClass_All`) hoặc **`Use North America, Europe, Asia, Middle East, and Africa`** (`PriceClass_200`) *(tránh `PriceClass_100` vì không có edge châu Á)*. *(Standard logging có thể tắt trong `dev` để tiết kiệm; `prod` nên bật log ra S3 có mã hóa).*
   - **Tab `Behaviors` → chọn `Default (*)` → `Edit`:**
     - **Compress objects automatically:** **`No`** *(segment video và ảnh đã nén sẵn)*
     - **Viewer protocol policy:** **`Redirect HTTP to HTTPS`**
     - **Allowed HTTP methods:** **`GET, HEAD, OPTIONS`** *(bắt buộc có `OPTIONS` cho CORS preflight)*
     - **Cache policy:** **`CachingOptimized`**
     - **Origin request policy:** `None`
     - **Response headers policy:** **`vod-dev-cors-security-headers`**
     - Bấm **Save changes**.

#### 2.3. Tách Cache Behavior cho Manifests (`*.m3u8` và `*.mpd`) ✅
Vào Distribution **`<CLOUDFRONT_DIST_ID>`** → tab **Behaviors** → **Create behavior**, tạo lần lượt 2 behaviors nằm **trước** `Default (*)`:
1. **Behavior 1 (`*.m3u8`):**
   - **Path pattern:** `*.m3u8`
   - **Origin:** `vod-dev-destination-<PROJECT_ID>.s3.ap-southeast-1.amazonaws.com`
   - **Compress objects automatically:** **`Yes`** *(file manifest là text, nén giúp tiết kiệm 60–80% băng thông egress)*
   - **Viewer protocol policy:** `Redirect HTTP to HTTPS`
   - **Allowed HTTP methods:** `GET, HEAD, OPTIONS`
   - **Cache policy:** `CachingOptimized` *(hợp lệ cho VOD tĩnh; nếu sau này làm Live thì dùng TTL ngắn 2–4s)*
   - **Origin request policy:** `None`
   - **Response headers policy:** `vod-dev-cors-security-headers`
   - Bấm **Create behavior**.
2. **Behavior 2 (`*.mpd`):** Cấu hình giống hệt Behavior 1, đổi **Path pattern** thành **`*.mpd`** *(chú ý có dấu chấm `.`)*.

| Precedence | Path pattern | Compress | Allowed methods | Cache policy | Response headers policy |
|---|---|---|---|---|---|
| `0` | `*.m3u8` | `Yes` | `GET, HEAD, OPTIONS` | `CachingOptimized` | `vod-dev-cors-security-headers` |
| `1` | `*.mpd` | `Yes` | `GET, HEAD, OPTIONS` | `CachingOptimized` | `vod-dev-cors-security-headers` |
| `2` | `Default (*)` | `No` | `GET, HEAD, OPTIONS` | `CachingOptimized` | `vod-dev-cors-security-headers` |

> **Ghi chú nén & TLS từ Live Audit:** CloudFront tự động nén Gzip/Brotli cho playlist `application/vnd.apple.mpegurl` và `application/dash+xml` có kích thước từ `1,000 B` – `10 MB` (file master test ngắn `< 1 KB` như `sample.m3u8` nặng `700 B` sẽ trả nguyên bản, các playlist dài `>= 1 KB` tự động được nén). Ngoài ra, khi dùng domain mặc định `*.cloudfront.net` (`CloudFrontDefaultCertificate: true`), AWS khóa `MinimumProtocolVersion: TLSv1`; khi lên `prod` với Custom Domain + chứng chỉ ACM (`us-east-1`), hãy nâng lên `TLSv1.2_2021`+, thu hẹp `Access-Control-Allow-Origin` và bật AWS WAF rate-based rules.

#### 2.4. Kiểm tra Bucket Policy cho Destination S3 (Hoàn tất khóa OAC) ✅
1. Nếu bước 2.2 đã tick `Allow private S3 bucket access to CloudFront`, CloudFront đã tự tạo OAC (`<CLOUDFRONT_OAC_ID>`) và tự ghi Bucket Policy vào `vod-dev-destination-<PROJECT_ID>`.
2. Vào **S3** → `vod-dev-destination-<PROJECT_ID>` → tab **Permissions** → **Bucket policy** kiểm tra có `Principal: {"Service": "cloudfront.amazonaws.com"}` và `Condition` chứa `AWS:SourceArn` của `arn:aws:cloudfront::<PROJECT_ID>:distribution/<CLOUDFRONT_DIST_ID>`. *(Khuyến nghị bảo mật: có thể bổ sung thêm `"AWS:SourceAccount": "<PROJECT_ID>"` vào cùng khối `Condition` để chống confused-deputy chặt hơn. Nếu chưa thấy policy, vào CloudFront → tab **Origins** → **Edit** → bấm **Copy policy** và dán vào S3.)*

---

### Bước 3: Tạo MediaConvert IAM Role & Job Templates ✅

#### 3.1. Tạo IAM Role Least-Privilege (`vod-dev-mediaconvert-role`) ✅
1. Vào **IAM** → **Roles** → **Create role**.
2. **Trusted entity type:** `AWS service` → **Use case:** `MediaConvert` → **Next** → **Next**. *(Nếu Console tự tick sẵn `AmazonS3FullAccess` / `AmazonAPIGatewayInvokeFullAccess` ở bước Add permissions mà không bỏ chọn được thì cứ bấm Next rồi gỡ ở bước 4.)*
3. **Role name:** `vod-dev-mediaconvert-role` → **Create role**.
4. Mở lại `vod-dev-mediaconvert-role`:
   - Tab **Permissions:** **Remove** toàn bộ managed policies mặc định (`AmazonS3FullAccess`, `AmazonAPIGatewayInvokeFullAccess` — tuyệt đối không dùng `*FullAccess`).
   - Bấm **Add permissions** → **Create inline policy** → tab **JSON** → dán policy chỉ cho phép đúng 2 buckets:
     ```json
     {
       "Version": "2012-10-17",
       "Statement": [
         {
           "Sid": "ReadSourceBucket",
           "Effect": "Allow",
           "Action": [
             "s3:GetObject",
             "s3:ListBucket"
           ],
           "Resource": [
             "arn:aws:s3:::vod-dev-source-<PROJECT_ID>",
             "arn:aws:s3:::vod-dev-source-<PROJECT_ID>/*"
           ]
         },
         {
           "Sid": "WriteDestinationBucket",
           "Effect": "Allow",
           "Action": [
             "s3:PutObject",
             "s3:ListBucket"
           ],
           "Resource": [
             "arn:aws:s3:::vod-dev-destination-<PROJECT_ID>",
             "arn:aws:s3:::vod-dev-destination-<PROJECT_ID>/*"
           ]
         }
       ]
     }
     ```
   - Đặt tên policy: `vod-dev-mediaconvert-s3-policy` → **Create policy**.
   - Tab **Trust relationships** → **Edit trust policy**: thêm `"sts:TagSession"` và điều kiện chống confused deputy (`aws:SourceAccount`, `aws:SourceArn`):
     ```json
     {
       "Version": "2012-10-17",
       "Statement": [
         {
           "Sid": "AllowMediaConvertAssumeRole",
           "Effect": "Allow",
           "Principal": {
             "Service": "mediaconvert.amazonaws.com"
           },
           "Action": [
             "sts:AssumeRole",
             "sts:TagSession"
           ],
           "Condition": {
             "StringEquals": {
               "aws:SourceAccount": "<PROJECT_ID>"
             },
             "ArnLike": {
               "aws:SourceArn": "arn:aws:mediaconvert:ap-southeast-1:<PROJECT_ID>:queues/Default"
             }
           }
         }
       ]
     }
     ```

#### 3.2. Tạo Job Templates trên MediaConvert (`ap-southeast-1`) ✅

> **Kiểm tra Region trước khi bắt đầu:** Góc trên bên phải AWS Console bắt buộc là **`Asia Pacific (Singapore) ap-southeast-1`**. Nếu lần đầu mở **AWS Elemental MediaConvert** ở Region này và thấy màn hình chào, bấm **`Get started`** (hoặc mở menu ☰ góc trên bên trái) → chọn **`Job templates`** → bấm **`Create template`**.

**Bố cục màn hình `Create template`:**
- Trên cùng là khung **`General information`** (tên template).
- Bên dưới chia **2 cột**:
  - **Cột trái (`Job template`):** Cây mục lục gồm `Input 1`, `Output groups`, và `Job settings`.
  - **Cột phải:** Form cấu hình chi tiết của mục bạn đang bấm bên cột trái.

##### A. Tạo template gốc `vod-dev-1080p-hls`

1. **Đặt tên (`General information` — trên cùng):**
   - **Name:** `vod-dev-1080p-hls`
   - **Description (tùy chọn):** `1080p ABR HLS template for vod-dev`
2. **Cấu hình cấp Job (`Job settings` ở cột trái):**
   - Bấm **`Settings`** (hoặc nhóm **`Timecode configuration`**):
     - **Timecode source:** Đổi thành **`Zero-based`** *(bắt buộc không để `Embedded` ở cấp Job để tương thích với Accelerated Transcoding sau này)*.
   - Bấm **`AWS integration`**:
     - **Queue:** Giữ mặc định (**`Default`** / để trống).
     - **Acceleration:** **`Disabled`** *(môi trường `dev` tránh tốn phí gấp 2–4x; `prod` dùng `Preferred`)*.
     - **IAM role:** Template không chọn IAM role (sẽ chọn `vod-dev-mediaconvert-role` lúc tạo Job ở Bước 4).
3. **Kiểm tra Input (`Input 1` ở cột trái):**
   - **Input file URL:** **Để trống** *(template không gắn file cố định)*.
   - Kéo xuống **`Audio selectors`** → **`Audio selector 1`**: đảm bảo **Selector type** = **`Track`** và **Tracks** = **`1`**.
4. **Thêm Output Group `Apple HLS`:**
   - Ở cột trái, ngay dòng **`Output groups`** → bấm **`Add`** → chọn **`Apple HLS`** → **`Select`**.
   - Bấm vào chữ **`Apple HLS` (nhóm cha)** ở cột trái, chỉnh bên cột phải:
     - **Destination:** `s3://vod-dev-destination-<PROJECT_ID>/manual-test/` *(khi chạy tự động ở Chặng 3 sẽ ghi đè theo `guid`)*
     - **Segment control:** giữ **`Segmented files`**
     - **Segment length (sec):** **`6`** *(bội số nguyên của `GOP = 2s`, chuẩn Apple HLS Authoring Spec)*
5. **Cấu hình chi tiết `Output 1` (`_1080p`):**
   Bấm vào **`Output 1`** (nằm dưới `Apple HLS` ở cột trái), điền bên cột phải từ trên xuống dưới:
   - **Khối `Output settings`:**
     - **Preset:** Giữ `No preset`
     - **Name modifier:** `_1080p` *(mỗi Output bắt buộc có Name modifier khác nhau)*
     - **Segment modifier:** Để trống
   - **Khối `Stream settings` → tab `Video`** *(thanh dọc nhỏ bên trái của `Stream settings`)*:
     - **Video codec:** **`MPEG-4 AVC (H.264)`**
     - **Width:** `1920` | **Height:** `1080`
     - **Scaling behavior / Framerate:** giữ mặc định (`Default` / `Follow source`)
     - **Rate control mode:** **`QVBR`**
     - **Max bitrate (bits/s):** `8500000` *(đơn vị là `bits/s`, gõ số nguyên `8500000`, **không** gõ `8.5M`)*
     - **QVBR quality level:** `8` *(**không** điền ô `Bitrate` cố định khi dùng `QVBR`)*
     - **Quality tuning level:** **`Single pass HQ`** *(hoặc `Single pass` trong `dev`; `Multi pass HQ` cho `prod`)*
     - **Codec profile:** **`High`** | **Codec level:** `Auto` | **Entropy encoding:** **`CABAC`** *(bắt buộc cho TẤT CẢ các rung, không hạ xuống Baseline/Main ở rung thấp)*
     - **GOP mode control / GOP size units:** chọn **`Specified, seconds`** (hoặc đổi **GOP size units** từ `Frames` sang **`Seconds`**)
     - **GOP size:** **`2`** *(tuyệt đối không để `Frames`)*
     - **Number of B-frames between reference frames:** **`3`** | **GOP B reference:** **`Enabled`**
     - **Reference frames:** **`3`** | **Dynamic sub-GOP:** **`Adaptive`** | **Adaptive quantization:** **`Auto`**
   - **Khối `Stream settings` → tab `Audio 1`** *(ngay dưới `Video` — KHÔNG bấm Remove audio)*:
     - **Audio source:** **`Audio Selector 1`** | **Audio codec:** **`AAC`**
     - **Coding mode:** **`Coding mode 2.0`** *(Stereo)* | **Sample rate (Hz):** **`48000`**
     - **Bitrate (bps):** **`128000`** *(128 kbps cho `1080p` và `2160p`; các rung từ `720p` trở xuống đặt `96000`)*
6. **Tạo các Output rungs còn lại (`Output 2` → `Output 5`):**
   Bấm lại vào **`Apple HLS`** ở cột trái → kéo xuống phần **`Outputs`** bấm **`Add output`** lần lượt tạo thêm 4 outputs *(hoặc tạo 2 outputs `_720p` và `_360p` trước nếu muốn test nhanh Chặng 1)*. Trong mỗi Output mới, **giữ y hệt** các thông số chung của `Output 1` (`H.264`, `QVBR`, `Single pass HQ`, `High`, `CABAC`, `GOP = 2 Seconds`, `B-frames = 3`, `GOP B reference = Enabled`, `Ref frames = 3`, `Dynamic sub-GOP = Adaptive`, `Adaptive quantization = Auto`, `Audio Selector 1`, `AAC`, `48000`, `2.0`), chỉ thay 6 giá trị sau:

   | Output | Name modifier | Width | Height | Max bitrate (`bits/s`) | QVBR quality level | Audio 1 Bitrate (`bps`) |
   |---|---|---|---|---|---|---|
   | Output 1 | `_1080p` | `1920` | `1080` | `8500000` | `8` | `128000` |
   | Output 2 | `_720p` | `1280` | `720` | `6000000` | `8` | `96000` |
   | Output 3 | `_540p` | `960` | `540` | `3500000` | `7` | `96000` |
   | Output 4 | `_360p` | `640` | `360` | `1500000` | `7` | `96000` |
   | Output 5 | `_270p` | `480` | `270` | `400000` | `7` | `96000` |

   Kéo xuống cuối trang → bấm **`Create`** để lưu **`vod-dev-1080p-hls`**.

##### B. Nhân bản (`Duplicate`) sang `vod-dev-720p-hls` và `vod-dev-2160p-hls`

1. **`vod-dev-720p-hls`:**
   - Ở danh sách **Job templates** → tick chọn **`vod-dev-1080p-hls`** → bấm **`Duplicate`**.
   - Đổi **Name** thành **`vod-dev-720p-hls`**.
   - Bấm **`Apple HLS`** ở cột trái → ở danh sách **`Outputs`** bên phải, xóa Output `_1080p` (giữ lại `_720p`, `_540p`, `_360p`, `_270p`) → bấm **`Create`**.
2. **`vod-dev-2160p-hls`:**
   - Ở danh sách **Job templates** → tick chọn **`vod-dev-1080p-hls`** → bấm **`Duplicate`**.
   - Đổi **Name** thành **`vod-dev-2160p-hls`**.
   - Bấm **`Apple HLS`** → **`Add output`** thêm rung 4K:
     - **Name modifier:** `_2160p` | **Width:** `3840` | **Height:** `2160`
     - **Video codec:** **`MPEG-4 AVC (H.264)`** *(bắt buộc `H.264` nếu giữ `Apple HLS` MPEG-TS `.ts`; chỉ dùng `H.265/HEVC` nếu đổi sang container **fMP4 / CMAF**)*
     - **Rate control:** `QVBR`, **Max bitrate:** `15000000`, **QVBR quality level:** `9`, **Quality tuning:** `Single pass HQ`
     - **Profile / GOP:** giữ đồng bộ y hệt các rung khác (`High`, `CABAC`, `GOP = 2 Seconds`, `B-frames = 3`, `GOP B reference = Enabled`, `Ref frames = 3`, `Dynamic sub-GOP = Adaptive`, `Adaptive quantization = Auto`)
     - **Audio 1:** `Audio Selector 1`, `AAC`, `48000`, `Coding mode 2.0`, **Bitrate:** `128000`
   - Bấm **`Create`**.

##### C. 3 điểm hay bấm nhầm nhất (kiểm tra trước khi bấm `Create`)
1. **Đơn vị GOP:** phải là **`2 Seconds`**, không để `2 Frames`.
2. **Đơn vị Max bitrate:** nhập số nguyên (`8500000`), không nhập `8.5M`, và không điền `Bitrate` cố định.
3. **Profile ở rung thấp:** `_540p`, `_360p`, `_270p` vẫn phải đặt **`High`** + **`CABAC`**.

---

### Bước 4 (Checkpoint 1): Test Transcode & Phát Video qua CloudFront ✅

1. Upload 1 file video ngắn 10–20 giây (tên viết thường không dấu cách, ví dụ `sample.mp4`) vào `vod-dev-source-<PROJECT_ID>`.
2. Vào **MediaConvert** (`ap-southeast-1`) → menu trái chọn **Job templates** (mục **Custom job templates**) → bấm vào tên **`vod-dev-1080p-hls`** *(hoặc **`vod-dev-720p-hls`** nếu video gốc ≤ 720p)* → bấm nút **`Create job`** ở trang chi tiết template. *(Hoặc tick chọn template rồi bấm `Create job` ngay ở bảng danh sách.)*
3. **Input 1 → Input file URL:** `s3://vod-dev-source-<PROJECT_ID>/sample.mp4`
4. **Apple HLS → Destination:** `s3://vod-dev-destination-<PROJECT_ID>/test-01/`
5. **Job settings → AWS integration → IAM role:** `vod-dev-mediaconvert-role` → bấm **Create**.
6. Đợi job chuyển **`Complete`** → vào **S3** bucket `vod-dev-destination-<PROJECT_ID>/test-01/` *(hoặc bấm link S3 ở phần **Output** trên trang Job; lưu ý tab `Output group details` trên UI MediaConvert chỉ hiện độ phân giải & thời lượng chứ không liệt kê tên file `.m3u8`)* để kiểm tra tên file master `.m3u8` chính xác (ví dụ `sample.m3u8`) → mở link `https://<CLOUDFRONT_DOMAIN>/test-01/sample.m3u8` trên trình phát HLS (Safari hoặc `hls.js` demo) để xác nhận video chạy mượt, không lỗi `403` hoặc `CORS`.
   - **Ghi chú CORS Preflight `OPTIONS` (từ Live Audit):** HLS/DASH `GET` và `HEAD` là Simple CORS request nên trả `HTTP 200 OK` mượt mà. Lưu ý nếu gửi trực tiếp `OPTIONS` tới CloudFront hiện sẽ nhận `HTTP 403 Forbidden` từ S3 (dù CloudFront vẫn gắn đủ `Access-Control-Allow-*` nhờ `OriginOverride: true`) do Destination S3 không bật S3 CORS và `OriginRequestPolicy: None` chuyển tiếp `OPTIONS` xuống S3 OAC. Nếu sau này web player gửi custom header như `Authorization` kích hoạt XHR preflight `OPTIONS`, hãy gắn một CloudFront Function ở `viewer-request` trả `204 No Content` ngay tại Edge (hoặc bật S3 CORS + `Managed-CORS-S3Origin`).
   - **Ghi chú Video dọc (`Portrait`):** File test `sample.mp4` (`576×1024`, `15.782s`) ở chế độ scaling mặc định của template (`DEFAULT`/`STRETCH_TO_OUTPUT`) sẽ kéo ra khung ngang `16:9` (kèm non-fatal warning `250004`); ở pipeline tự động Chặng 3, hàm `vod-dev-encode-submit` đã hỗ trợ biến môi trường `PORTRAIT_SCALING_FIT="true"` để tự động chuyển sang `FIT_NO_UPSCALE` cho video dọc.

---

## CHẶNG 2: Dữ liệu, Thông báo & Các Lambda Functions

Mục tiêu: Dựng DynamoDB theo dõi trạng thái qua `guid`, kênh SNS/SQS, và các Lambda functions xử lý từng bước.

### Bước 5: Tạo Amazon DynamoDB Table (`vod-dev-jobs`) ✅

1. Vào **DynamoDB** (`ap-southeast-1`) → **Tables** → **Create table**.
2. **Table name:** `vod-dev-jobs`
3. **Partition key:** `guid` (Kiểu: **`String`**) *(không cần Sort key cho cấu trúc chuẩn `guid`)*
4. **Table settings:** chọn **Customize settings**:
   - **Table class:** `DynamoDB Standard`
   - **Read/write capacity settings:** **`On-demand`** (`PAY_PER_REQUEST`, idle = \$0, tự scale khi cần; lưu ý đổi capacity mode trên DynamoDB có cooldown 24 giờ nên chọn đúng `On-demand` ngay từ đầu).
   - **Encryption at rest:** `Owned by Amazon DynamoDB` *(miễn phí; lên `prod` nếu cần audit KMS qua CloudTrail thì chọn KMS key riêng)*.
   - **Point-in-time recovery (PITR):** Tắt trong `dev` để tiết kiệm *(khuyến nghị bật trên `prod`)*.
5. *(Khuyên dùng theo `help_level = HIGH`)* Sau khi tạo xong table, nếu muốn query theo `srcVideo` hoặc `workflowStatus` nhanh sau này, có thể thêm **Global Secondary Index (GSI)** (vd `srcVideo-startTime-index`), nhưng chưa bắt buộc cho bước đầu. *(Lưu ý: key schema và projection type của GSI là bất biến sau khi tạo.)*
6. Bấm **Create table** (đợi vài giây chuyển sang **`Active`**).

### Bước 6: Tạo Amazon SNS Topics & Amazon SQS Queue ✅

#### 6.1. Tạo 3 SNS Topics
Vào **Amazon SNS** (`ap-southeast-1`) → **Topics** → **Create topic** (bắt buộc chọn **Type: `Standard`**, vì Email subscription không hỗ trợ `FIFO`; môi trường `prod` nên bật SSE-KMS cho topic chứa metadata lỗi):
1. `vod-dev-ingest` (thông báo bắt đầu ingest)
2. `vod-dev-publish` (thông báo hoàn tất kèm CloudFront URLs)
3. `vod-dev-error` (thông báo lỗi pipeline / MediaConvert)

Với mỗi topic vừa tạo → **Create subscription**:
- **Protocol:** `Email` *(hoặc `Email-JSON` nếu muốn nhận payload JSON raw)*
- **Endpoint:** nhập email của bạn → **Create subscription**
- Mở hộp thư email (kiểm tra cả Spam/Updates) và bấm **`Confirm subscription`** cho cả 3 email để trạng thái chuyển thành **`Confirmed`**!

#### 6.2. Tạo SQS Queue + Dead-Letter Queue (DLQ)
1. Vào **Amazon SQS** (`ap-southeast-1`) → **Create queue** (`Standard`):
   - Tạo trước DLQ: **`vod-dev-output-dlq`** (giữ mặc định; `SSE-SQS` bật sẵn miễn phí).
2. Tạo queue chính: **`vod-dev-output`** (`Standard`):
   - **Configuration (khuyên dùng):** Đặt **Receive message wait time** = **`20` seconds** (*long polling*, giảm số lần poll rỗng và tiết kiệm request SQS khi có consumer đọc; môi trường `prod` dùng thêm KMS encryption).
   - **Dead-letter queue:** `Enabled` → chọn ARN của `vod-dev-output-dlq`, **Maximum receives:** `3`.

### Bước 7: Build MediaInfo Layer & Tạo các Lambda Functions

> **Gợi ý kiến trúc (`help_level = HIGH`):** Theo tài liệu gốc có ~10 Lambda functions (dễ hiểu từng trách nhiệm, dễ mở rộng logic). Ngoài ra, trong thực tế hiện đại, các bước đơn giản như ghi DynamoDB hoặc publish SNS/SQS có thể dùng trực tiếp **Step Functions AWS SDK integrations** để giảm số Lambda cần quản lý. Trong hướng dẫn hands-on bám sát reference doc này, mình liệt kê đầy đủ các Lambda theo kiến trúc gốc để bạn nắm trọn luồng.

#### 7.1. Chuẩn bị & Upload MediaInfo Lambda Layer (`x86_64` / Amazon Linux 2023) ✅
Binary `mediainfo` trên Windows **không chạy được** trên AWS Lambda Linux, đồng thời bản `pymediainfo` cài sẵn từ PyPI không biên dịch kèm `libcurl` nên không đọc trực tiếp được `https://` S3 Presigned URL. Dự án đã chuẩn bị sẵn [Dockerfile](../layers/mediainfo/Dockerfile) chạy trên `amazonlinux:2023` (`linux/amd64`) biên dịch `MediaInfo CLI 26.10` với `--with-libcurl` (kèm `--allowerasing` xử lý `curl-minimal`), nén `bin/mediainfo` thành `layers/mediainfo/mediainfo-layer.zip` (`4.0 MB`, quyền `0o755`, đã kiểm thử chạy trực tiếp trên container `public.ecr.aws/lambda/python:3.12` đọc S3 Presigned URL).

- **Nếu cần build lại từ Docker:**
  ```powershell
  cd layers/mediainfo
  docker build --target export --output type=local,dest=. .
  ```
- **Thao tác upload lên AWS Lambda Console:**
  1. Vào **AWS Lambda** (kiểm tra góc trên bên phải là **`Asia Pacific (Singapore) ap-southeast-1`**) → menu trái chọn **`Layers`** → bấm **`Create layer`**.
  2. **Name:** `vod-dev-mediainfo-layer`
  3. **Description (tùy chọn):** `MediaInfo CLI 26.10 with libcurl for x86_64 Amazon Linux 2023`
  4. **Upload:** Chọn **`Upload a .zip file`** → bấm **Upload** → chọn `<project-root>/layers/mediainfo/mediainfo-layer.zip` *(file nặng 4.0 MB < 10 MB nên upload trực tiếp trên Console không cần qua S3)*.
  5. **Compatible architectures - optional:** Tick **`x86_64`** *(bắt buộc đúng `x86_64`, không chọn `arm64`)*.
  6. **Compatible runtimes - optional:** Chọn **`Python 3.12`** *(có thể chọn thêm **`Node.js 22.x`** nếu cần)*.
  7. Bấm **`Create`**. *(Khi gắn vào Lambda, binary sẽ nằm sẵn tại `/opt/bin/mediainfo`.)*

#### 7.2. Tạo các Lambda Functions & IAM Roles (Least-Privilege) ✅
Mỗi Lambda dùng chung hoặc tách IAM Role theo nguyên tắc chỉ cấp đúng resource ARN cần thiết (kèm `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents` cho CloudWatch Logs):

1. **`vod-dev-step-functions-trigger`** *(kích hoạt từ S3 Event)*:
   - Nhiệm vụ: Nhận event S3 `ObjectCreated`, tạo `guid` (`uuid4`), khởi chạy **Ingest Step Function**.
   - Quyền cần: `states:StartExecution` trên ARN của `vod-dev-ingest`.
2. **`vod-dev-input-validate`** *(Bước 1 của Ingest)*:
   - Nhiệm vụ: Đọc env vars mặc định (`SRC_BUCKET`, `DEST_BUCKET`, `CLOUDFRONT_DOMAIN`, `ARCHIVE_SOURCE`, `FRAME_CAPTURE`, `WORKFLOW_TRIGGER`, v.v.). Nếu mode `MetadataFile`, tải file `.json` từ Source S3 để ghi đè cấu hình cho từng video; kiểm tra `s3:HeadObject` xác nhận video tồn tại.
   - Quyền cần: `s3:GetObject`, `s3:HeadObject`/`ListBucket` trên `vod-dev-source-<PROJECT_ID>`.
3. **`vod-dev-mediainfo`** *(Bước 2 của Ingest — gắn `MediaInfo` Layer)*:
   - Nhiệm vụ: Sinh S3 Presigned `GET` URL tạm thời (vd 15 phút) cho video gốc → gọi `mediainfo --Output=JSON <presigned_url>` → trả về `width`, `height`, `duration`, `codec`, `aspectRatio`, `frameRate`.
   - Quyền cần: `s3:GetObject` trên `vod-dev-source-<PROJECT_ID>/*`.
4. **`vod-dev-dynamo-update`** *(dùng chung cho Ingest, Processing, Publishing)*:
   - Nhiệm vụ: Ghi/cập nhật item theo khóa `guid` vào bảng `vod-dev-jobs`.
   - Quyền cần: `dynamodb:PutItem`, `dynamodb:UpdateItem`, `dynamodb:GetItem` trên ARN bảng `vod-dev-jobs`.
5. **`vod-dev-sns-publish`** *(dùng cho Ingest & Publishing)*:
   - Nhiệm vụ: Gửi thông báo tóm tắt JSON hoặc link phát video lên SNS topic tương ứng.
   - Quyền cần: `sns:Publish` trên ARN của `vod-dev-ingest` và `vod-dev-publish`.
6. **`vod-dev-process-execute`** *(Bước cuối của Ingest)*:
   - Nhiệm vụ: Gọi `states:StartExecution` khởi chạy `vod-dev-processing` với cùng `guid`.
   - Quyền cần: `states:StartExecution` trên ARN của `vod-dev-processing`.
7. **`vod-dev-profiler`** *(Bước 1 của Processing)*:
   - Nhiệm vụ: Đọc `height`/`width` từ MediaInfo để chọn template (`vod-dev-2160p-hls`, `vod-dev-1080p-hls`, hoặc `vod-dev-720p-hls`, hoặc `jobTemplate` tùy chỉnh từ metadata JSON), áp dụng `frameCapture` và `inputRotate`. *(Gợi ý `help_level: HIGH`: nếu video đầu vào là video dọc `width < height` như `576×1024`, có thể ghi đè `ScalingBehavior = "FIT"` / `"FIT_NO_UPSCALE"` hoặc đảo cặp kích thước dọc là số chẵn để tránh tạo viền đen 2 bên.)*
   - Quyền cần: `dynamodb:GetItem` (nếu cần đọc thêm) / thuần logic xử lý + đọc MediaConvert template nếu cần.
8. **`vod-dev-encode-submit`** *(Bước Encode của Processing)*:
   - Nhiệm vụ: Gọi `mediaconvert:CreateJob` tới endpoint vùng `https://mediaconvert.ap-southeast-1.amazonaws.com` (KHÔNG gọi `describe-endpoints`), gắn `UserMetadata: {"guid": ..., "workflow": "vod-dev"}`, đặt `TimecodeConfig.Source = "ZEROBASED"`, truyền `ClientRequestToken = guid` để idempotent.
   - Quyền cần: `mediaconvert:CreateJob`, `mediaconvert:GetJobTemplate` và **`iam:PassRole`** chỉ trên ARN của `vod-dev-mediaconvert-role`.
9. **`vod-dev-publish-trigger`** *(kích hoạt từ EventBridge `COMPLETE`)*:
   - Nhiệm vụ: Nhận event `MediaConvert Job State Change` (`COMPLETE`) → khởi chạy `vod-dev-publishing`.
   - Quyền cần: `states:StartExecution` trên ARN của `vod-dev-publishing`.
10. **`vod-dev-output-validate`** *(Bước 1 của Publishing)*:
    - Nhiệm vụ: Đọc `outputGroupDetails` từ event MediaConvert, query `vod-dev-jobs` theo `guid`, tạo S3 paths và CloudFront playback URLs chính xác.
    - Quyền cần: `dynamodb:GetItem` trên `vod-dev-jobs`, `mediaconvert:GetJob` (nếu cần lấy thêm detail).
11. **`vod-dev-archive-source`** *(tùy chọn Archive)*:
    - Nhiệm vụ: Gắn S3 Object Tag (`archive = GLACIER` hoặc `DEEP_ARCHIVE`) lên video gốc trong `vod-dev-source-<PROJECT_ID>`.
    - Quyền cần: `s3:PutObjectTagging` trên `vod-dev-source-<PROJECT_ID>/*`.
12. **`vod-dev-mediapackage-assets`** *(tùy chọn MediaPackage VOD)*:
    - Nhiệm vụ: Tạo Asset mới trong MediaPackage VOD Packaging Group trỏ tới file `.smil`/HLS trong Destination S3.
    - Quyền cần: `mediapackage-vod:CreateAsset`, `mediapackage-vod:DescribeAsset`.
13. **`vod-dev-sqs-publish`** *(tùy chọn SQS)*:
    - Nhiệm vụ: Gửi payload output JSON vào `vod-dev-output`.
    - Quyền cần: `sqs:SendMessage` trên ARN của `vod-dev-output`.
14. **`vod-dev-error-handler`** *(bắt lỗi toàn hệ thống)*:
    - Nhiệm vụ: Ghi `workflowStatus = "ERROR"` + `errorMessage` vào DynamoDB `vod-dev-jobs` và gửi thông báo tới `vod-dev-error`.
    - Quyền cần: `dynamodb:UpdateItem` trên `vod-dev-jobs`, `sns:Publish` trên `vod-dev-error`.

**Checkpoint 2 & Kết quả Live Audit Lớp Lambda/IAM:** ✅ Đã kiểm thử thực tế chuỗi `vod-dev-input-validate` (310.88 ms, 93 MB) → `vod-dev-mediainfo` (1204.47 ms, 111 MB) → `vod-dev-profiler` (2.14 ms, 32 MB) với `sample.mp4` (`576×1024`, tự chọn `vod-dev-720p-hls`).
- **100% Code-vs-AWS Parity:** Cả 14/14 gói `.zip` triển khai trên AWS khớp byte-for-byte với `lambdas/*/lambda_function.py`, và `vod-dev-mediainfo-layer:1` khớp 100% SHA-256 với `layers/mediainfo/mediainfo-layer.zip`.
- **Phân tầng Timeout & Memory an toàn:** `vod-dev-mediainfo` dùng `256 MB` RAM với chuỗi timeout `subprocess 45s < Lambda 60s < Step Functions 90s`; 13 hàm còn lại dùng `128 MB` RAM với `Lambda Timeout (10s–30s) < Step Functions TimeoutSeconds (30s–45s)` để Lambda luôn chủ động trả mã lỗi trước khi State Machine cắt timeout.
- **Chuẩn mực IAM Least-Privilege (`0` Managed Policies):** Cả 14 roles không gắn bất kỳ `*FullAccess` nào (quyền CloudWatch Logs cũng khóa đúng ARN `/aws/lambda/vod-dev-*`). Đặc biệt `vod-dev-encode-submit-role` khóa chặt `iam:PassRole` vào `vod-dev-mediaconvert-role` kèm điều kiện `iam:PassedToService = "mediaconvert.amazonaws.com"` và giới hạn template `jobTemplates/vod-dev-*` *(lưu ý: nếu dùng `jobTemplate` tùy chỉnh qua `MetadataFile` ở Bước 11, tên template vẫn phải bắt đầu bằng tiền tố `vod-dev-`)*.
- **Biến môi trường chờ Chặng 4:** Trên `vod-dev-mediapackage-assets`, biến `MEDIAPACKAGE_SOURCE_ROLE_ARN=""` đang để chuỗi rỗng an toàn khi `ENABLE_MEDIA_PACKAGE="false"`; nhớ điền ARN của `vod-dev-mediapackage-source-role` trước khi bật `ENABLE_MEDIA_PACKAGE="true"` ở Bước 11.4.

---

## CHẶNG 3: Tự động hóa với Step Functions & EventBridge

Mục tiêu: Nối toàn bộ các bước lại thành 3 State Machines tự chạy hoàn toàn khi có file mới upload lên S3.

### Bước 8: Tạo 3 AWS Step Functions State Machines (`ap-southeast-1`)

#### 8.1. Tạo 3 IAM Execution Roles & 3 file ASL JSON (`JSONata`) ✅
- Đã tạo 3 IAM Roles qua AWS CLI theo nguyên tắc **Least-Privilege** + **Confused Deputy Protection** (`aws:SourceAccount = <PROJECT_ID>`, `aws:SourceArn` khóa chặt đúng ARN từng State Machine, không dùng `Resource: "*"`):
  1. **`vod-dev-ingest-sfn-role`** (Inline policy `vod-dev-ingest-sfn-policy`: `lambda:InvokeFunction` vào 6 Lambda: `input-validate`, `mediainfo`, `dynamo-update`, `sns-publish`, `process-execute`, `error-handler`).
  2. **`vod-dev-processing-sfn-role`** (Inline policy `vod-dev-processing-sfn-policy`: `lambda:InvokeFunction` vào 4 Lambda: `profiler`, `encode-submit`, `dynamo-update`, `error-handler`).
  3. **`vod-dev-publishing-sfn-role`** (Inline policy `vod-dev-publishing-sfn-policy`: `lambda:InvokeFunction` vào 7 Lambda: `output-validate`, `archive-source`, `mediapackage-assets`, `dynamo-update`, `sqs-publish`, `sns-publish`, `error-handler`).
- Đã soạn và xác thực qua `aws stepfunctions validate-state-machine-definition` (`result: "OK"`, `diagnostics: []`) cho 3 file định nghĩa ASL JSONata trong `stepfunctions/`:
  - [vod-dev-ingest.asl.json](../stepfunctions/vod-dev-ingest.asl.json)
  - [vod-dev-processing.asl.json](../stepfunctions/vod-dev-processing.asl.json)
  - [vod-dev-publishing.asl.json](../stepfunctions/vod-dev-publishing.asl.json)

> **Quy ước thiết kế ASL (`QueryLanguage: "JSONata"`):**
> - Dùng optimized integration `arn:aws:states:::lambda:invoke` kèm version qualifier `:$LATEST`, truyền `$states.input` và lấy `$states.result.Payload`.
> - Mỗi `Task` chính đều gắn `TimeoutSeconds` (`30s`–`90s`), `Retry` tối đa 3 lần (exponential backoff + `FULL` jitter cho lỗi tạm thời của Lambda SDK) và `Catch` (`States.ALL`) thu `guid`/`Error`/`Cause` đẩy về `ErrorHandler` (`vod-dev-error-handler`) → kết thúc ở `WorkflowFailed` (`Fail`) để Execution hiển thị đúng trạng thái `Failed`. *(Lưu ý: `States.ALL` không bắt được các lỗi runtime/quota hệ thống như `States.Runtime` hay `States.DataLimitExceeded` >256 KiB.)*
> - **Logging (Dev vs Prod):** Trong môi trường `dev`, giữ **Logging = `Off`** vì `Standard` workflow đã lưu sẵn toàn bộ lịch sử Input/Output từng step 90 ngày trên Step Functions Console (và tránh phải thêm quyền `logs:*` với `Resource: "*"`). Khi lên `prod`, bật `ERROR`/`ALL` và mã hóa Log Group bằng Customer-Managed KMS Key.

#### 8.2. Tạo 3 State Machines trên AWS Step Functions Console (`ap-southeast-1`) ✅
Vào **AWS Step Functions** (selected Region **`ap-southeast-1`**) → **State machines** → **Create state machine** → chọn **Create from blank**:
1. Chuyển sang tab **Code**: xóa JSON mẫu, copy nội dung từ file `.asl.json` tương ứng, thay toàn bộ `<PROJECT_ID>` thành Project ID 12 chữ số của bạn (hoặc copy trực tiếp từ 3 file local git-ignored `stepfunctions/*.asl.local.json` đã điền sẵn tham số) rồi dán vào editor; bấm tab **Design** kiểm tra sơ đồ các nhánh không có lỗi.
2. Mở tab **Config**:
   - **State machine name:** nhập **chính xác** tên theo bảng dưới *(khớp 1-1 với ENV của Lambda trigger và `aws:SourceArn` trong Trust Policy)*.
   - **Type:** chọn **`Standard`** *(exactly-once, không tạo trùng job MediaConvert)*.
   - **Permissions → Execution role:** chọn **Choose an existing role** → chọn đúng Role tương ứng.
   - **Logging → Log level:** chọn **`Off`**.
3. Nhấn **Create** cho lần lượt từng State Machine:

| State machine name | Execution role | File ASL `.asl.json` | Luồng states chính |
| :--- | :--- | :--- | :--- |
| **`vod-dev-ingest`** | `vod-dev-ingest-sfn-role` | `stepfunctions/vod-dev-ingest.asl.json` | `InputValidate` → `MediaInfo` → `DynamoUpdate` → `SnsChoice` (`enableSns == true` → `SnsPublish`) → `ProcessExecute` *(+ `Catch` → `ErrorHandler` → `WorkflowFailed`)* |
| **`vod-dev-processing`** | `vod-dev-processing-sfn-role` | `stepfunctions/vod-dev-processing.asl.json` | `Profiler` → `EncodingProfileCheck` (`CustomJobTemplate` / `MissingJobTemplate`) → `AcceleratedTranscodingCheck` (`StandardTranscoding`) → `FrameCaptureCheck` (`SkipFrameCapture`) → `EncodeJobSubmit` → `DynamoUpdate` *(+ `Catch` → `ErrorHandler` → `WorkflowFailed`)* |
| **`vod-dev-publishing`** | `vod-dev-publishing-sfn-role` | `stepfunctions/vod-dev-publishing.asl.json` | `OutputValidate` → `ArchiveChoice` (`ArchiveSource`) → `MediaPackageChoice` (`MediaPackageAssets`) → `DynamoUpdate` → `SqsChoice` (`SqsPublish`) → `SnsChoice` (`SnsPublish`) → `PublishComplete` *(+ `Catch` → `ErrorHandler` → `WorkflowFailed`)* |

### Bước 9: Gắn S3 Event Notification & EventBridge Rules

#### 9.1. S3 Event Notification (trên `vod-dev-source-<PROJECT_ID>`) ✅
- S3 Event Notification chỉ cho phép **1 `Suffix` cho mỗi rule** (không hỗ trợ dấu phẩy hay wildcard `*`, phân biệt hoa/thường), nên ở mode **`VideoFile`** cần tạo 5 notifications riêng biệt trỏ về `vod-dev-step-functions-trigger`:
  - `vod-dev-ingest-mp4` (`.mp4`), `vod-dev-ingest-mov` (`.mov`), `vod-dev-ingest-m4v` (`.m4v`), `vod-dev-ingest-mpg` (`.mpg`), `vod-dev-ingest-m2ts` (`.m2ts`) — **Event types:** `All object create events` (`s3:ObjectCreated:*`).
  - **Mẹo quyền Lambda:** Tạo rule đầu tiên từ **Lambda Console → `vod-dev-step-functions-trigger` → Add trigger → S3** để Lambda tự gắn Resource-based Policy (`s3.amazonaws.com` + `AWS:SourceAccount`/`AWS:SourceArn`), sau đó các suffix còn lại có thể thêm trực tiếp trên **S3 Console** (hoặc qua CLI `aws s3api put-bucket-notification-configuration` giữ nguyên các rule cũ).
- Nếu sau này chuyển sang mode **`MetadataFile`** (Bước 11): chỉ giữ notification cho đuôi `.json` *(nhớ upload video xong hoàn toàn rồi mới upload `.json`)*.

#### 9.2. Amazon EventBridge Rules (`ap-southeast-1`) ✅
Vào **Amazon EventBridge** (selected Region **`ap-southeast-1`**) → **Rules** → **Create rule** (`default` event bus) → chọn **`Advanced Builder`**:
1. **Rule 1 (`vod-dev-mediaconvert-complete`):**
   - **Creation method:** `Custom pattern (JSON editor)` → dán **Event pattern:**
     ```json
     {
       "source": ["aws.mediaconvert"],
       "detail-type": ["MediaConvert Job State Change"],
       "detail": {
         "status": ["COMPLETE"],
         "userMetadata": {
           "workflow": ["vod-dev"]
         }
       }
     }
     ```
   - **Target:** `AWS service` → `Lambda function` → **`vod-dev-publish-trigger`**, giữ **Configure target input = `Matched events`**.
2. **Rule 2 (`vod-dev-mediaconvert-error`):**
   - **Event pattern:** giống trên nhưng `"status": ["ERROR"]`.
   - **Target:** `Lambda function` → **`vod-dev-error-handler`**, giữ **Configure target input = `Matched events`**.
3. **Quyền cho Lambda target (`help_level: HIGH` & Xác thực Live AWS):** Không cần tự tạo IAM Role trước và **tuyệt đối không chọn** `vod-dev-publish-trigger-role` / `vod-dev-error-handler-role` (đó là Execution Role của bản thân Lambda, không phải của EventBridge). EventBridge Console hỗ trợ 2 cơ chế ủy quyền chuẩn:
   - **Cách đang chạy trên Live AWS (`Target Execution Role`):** Trong `Enhanced/Advanced Builder`, chọn **`Create a new role for this specific resource`** — Console tự sinh IAM Role riêng `service-role/Amazon_EventBridge_Invoke_Lambda_*` cho từng rule với Trust Policy `events.amazonaws.com` khóa chặt cả `aws:SourceAccount = "<PROJECT_ID>"` lẫn `aws:SourceArn` của rule, và chỉ cấp `lambda:InvokeFunction` đúng vào Lambda đích. *(Lưu ý giao diện Console: khi dùng Target Execution Role thay vì Resource-based Policy trên Lambda, sơ đồ `Function overview → Triggers` bên trong Lambda Console sẽ không hiện biểu tượng EventBridge — bạn kiểm tra kết nối trực tiếp tại `EventBridge → Rules → Targets`.)*
   - **Hoặc dùng `Lambda Resource-based Policy`** (tự gắn khi tạo trên trình tạo rule cổ điển / CLI `lambda add-permission`).
   - *(Khuyến nghị `prod`: gắn thêm SQS `DeadLetterConfig` cho các EventBridge targets và tạo thêm 1 EventBridge rule lắng nghe `aws.states` `Step Functions Execution Status Change` ở trạng thái `FAILED`/`TIMED_OUT`/`ABORTED` để bắt cả các lỗi runtime/vượt ngưỡng payload >256 KiB nằm ngoài phạm vi `States.ALL`.)*

### Bước 10 (Checkpoint 3): Test Pipeline Tự động End-to-End ⬜

1. Upload 1 clip `.mp4` ngắn (10–20 giây, tên viết thường không dấu cách) lên `vod-dev-source-<PROJECT_ID>` *(lưu ý: `sample.mp4` đã upload từ Chặng 1 trước khi gắn S3 Notification sẽ không tự chạy lại — cần upload lại hoặc upload file mới)*.
2. Quan sát lần lượt trên AWS Console:
   - **Step Functions → `vod-dev-ingest`:** chạy `Succeeded`.
   - **Step Functions → `vod-dev-processing`:** chạy `Succeeded` và tạo job trên **MediaConvert**.
   - **MediaConvert → Jobs:** job chuyển `Complete`.
   - **EventBridge** tự kích hoạt **`vod-dev-publishing`**: chạy `Succeeded`.
3. Kiểm tra kết quả:
   - Bản ghi trong **DynamoDB `vod-dev-jobs`** có đủ thông số MediaInfo, Job ID và CloudFront URLs.
   - Message JSON xuất hiện trong **SQS `vod-dev-output`**.
   - Email thông báo nhận được từ **SNS `vod-dev-publish`** kèm link phát video.
   - Mở link CloudFront `.m3u8` và kiểm tra phát thành công!

---

## CHẶNG 4: Tính năng mở rộng & Chuyển sang Terraform IaC

### Bước 11: Thử nghiệm các tính năng nâng cao tùy chọn
1. **Mode `MetadataFile`:** Đổi S3 Event suffix sang `.json`, upload video trước rồi upload file `.json` (ví dụ `{"srcVideo": "sample.mp4", "frameCapture": true, "jobTemplate": "vod-dev-720p-hls"}`).
2. **Frame Capture (Thumbnails):** Bật `frameCapture = true` để MediaConvert tạo ảnh JPG theo khoảng thời gian.
3. **Archive Source (Glacier):** Trên `vod-dev-source-<PROJECT_ID>` → tab **Management** → **Create lifecycle rule** lọc theo Tag `archive = GLACIER` (chuyển sang Glacier sau 7 ngày). *(Trong dev chỉ thử gắn tag kiểm tra, sau đó xóa file test để không tốn phí lưu trữ tối thiểu của Glacier.)*
4. **MediaPackage VOD (`mediapackage-vod`):**
   - Lưu CDN authorization secret (UUID v4) vào **AWS Secrets Manager**.
   - Tạo **MediaPackage VOD Packaging Group** (`vod-dev-pkg-group`) gắn Secrets Manager + IAM Role đọc Destination S3 và đọc Secrets Manager.
   - Tạo **Packaging Configurations** (HLS, DASH, CMAF).
   - Bật `enableMediaPackage = true` để Step Functions gọi `vod-dev-mediapackage-assets` và thêm origin MediaPackage vào CloudFront (gửi kèm custom header `X-MediaPackage-CDNIdentifier`).

### Bước 12: Đóng gói toàn bộ sang Terraform IaC
Sau khi đã nắm rõ mọi luồng dữ liệu, event payload và IAM policies trên Console:
1. Xây dựng cấu trúc Terraform modules trong `infra/` tuân thủ [terraform-style-guide](../.agents/skills/terraform-style-guide/SKILL.md) và [refactor-module](../.agents/skills/refactor-module/SKILL.md) *(nhớ khai báo rõ `aws_cloudwatch_log_group` với `retention_in_days = 7` hoặc `14` cho `dev` thay vì `Never expire` mặc định, bổ sung `aws:SourceAccount` cho Trust Policy của Lambda roles, và bật PITR/DeletionProtection/SSE-KMS cho biến môi trường `prod`)*.
2. Viết unit tests `.tftest.hcl` với `mock_provider` theo [terraform-test](../.agents/skills/terraform-test/SKILL.md) để kiểm tra logic mà không tốn chi phí AWS.
3. Chọn 1 trong 2 cách chuyển giao:
   - **Cách sạch nhất (khuyên dùng):** `terraform apply` bộ hạ tầng Terraform mới (với prefix riêng như `vod-iac-dev` hoặc xóa bản Console trước khi tạo lại), sau đó dọn toàn bộ tài nguyên bấm tay trên Console.
   - **Hoặc import:** Dùng [terraform-search-import](../.agents/skills/terraform-search-import/SKILL.md) (Terraform `>= 1.14`) để đưa các tài nguyên sẵn có vào Terraform state.

---

## Bảng xử lý lỗi thường gặp (Troubleshooting)

| Triệu chứng | Nguyên nhân phổ biến | Cách xử lý |
|---|---|---|
| CloudFront trả **`403 Access Denied`** | Chưa gắn Bucket Policy cho Destination S3, hoặc `aws:SourceArn` sai Distribution ARN, hoặc Bucket vẫn bật ACL | Copy lại OAC policy từ CloudFront Origin dán vào Destination Bucket Policy; đảm bảo `ACLs disabled` |
| Trình phát web (`hls.js`/`dash.js`) báo **CORS error** | Thiếu Response Headers Policy trên Behavior | Gắn `vod-dev-cors-security-headers` (có `Origin override: Yes`) cho cả `*.m3u8`, `*.mpd` và `Default (*)` |
| MediaConvert báo lỗi khi bật **Accelerated Transcoding** | `TimecodeConfig.Source` ở cấp Job đang là `EMBEDDED` | Đổi `Timecode source` cấp Job sang `Zero-based` (`ZEROBASED`) |
| Player bị khựng/lỗi khi chuyển độ phân giải ABR | Các rung có `GOP size` hoặc `Profile` khác nhau | Đặt đồng nhất `GOP = 2s`, `H.264 High + CABAC` cho **mọi** rung, HLS segment = `6s` |
| Lambda tự trigger lặp vô tận | Dùng chung 1 bucket cho source và output mà không filter | Luôn tách riêng Source S3 và Destination S3 |
| MediaPackage trả **403** cho CloudFront | Thiếu hoặc sai header `X-MediaPackage-CDNIdentifier` so với secret trong Secrets Manager | Kiểm tra lại value secret và custom origin header trên CloudFront |
| Không gắn được `vod-dev-cors-security-headers` trên CloudFront | Đang chọn nhầm gói Flat-rate `Free` hoặc `Pro` (chỉ hỗ trợ Managed Policy) | Chuyển Distribution sang **`Pay as you go`** hoặc dùng AWS Managed Policy `CORS-with-preflight-and-SecurityHeadersPolicy` |
| MediaConvert báo lỗi với rung `2160p` H.265 | `Apple HLS` mặc định dùng MPEG-TS (`.ts`), không hỗ trợ H.265/HEVC | Đổi rung `2160p` sang **`H.264`**, hoặc dùng container **fMP4 / CMAF** nếu cần H.265 |
| MediaConvert báo lỗi validation khi đặt QVBR | Nhập nhầm trường `Bitrate` cố định thay vì `Max bitrate` | Xóa `Bitrate`, chỉ điền `Max bitrate` + `QVBR quality level` |
| Step Functions báo `AccessDeniedException` / không assume được Role | Tên State Machine tạo sai so với `aws:SourceArn` hoặc bật Logging `ALL`/`ERROR` khi Role chưa có quyền `logs:*` | Kiểm tra tên State Machine khớp chính xác `vod-dev-ingest` / `processing` / `publishing` và giữ **Logging = `Off`** trong dev |
| Không thấy biểu tượng EventBridge ở `Function overview → Triggers` của `vod-dev-publish-trigger` / `vod-dev-error-handler` | EventBridge Rule đang gọi Lambda qua **Target IAM Execution Role** (`service-role/Amazon_EventBridge_Invoke_Lambda_*`) thay vì Lambda Resource-based Policy | Hành vi hiển thị bình thường của AWS Console — kiểm tra trạng thái `ENABLED` và target tại **EventBridge → Rules → Targets** |
| Dùng `jobTemplate` tùy chỉnh trong `MetadataFile` nhưng `EncodeJobSubmit` báo `AccessDeniedException` | Inline policy của `vod-dev-encode-submit-role` giới hạn ARN `jobTemplates/vod-dev-*` | Đặt tên MediaConvert Job Template tùy chỉnh bắt đầu bằng tiền tố **`vod-dev-`** |
