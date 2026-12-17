# Video Processing Platform — Video on Demand on AWS

Triển khai thực chiến kiến trúc tham chiếu [**Video on Demand on AWS**](https://docs.aws.amazon.com/solutions/latest/video-on-demand-on-aws/solution-overview.html) trong môi trường `dev` (`vod-dev`, selected Region **`ap-southeast-1`**), kết hợp lộ trình **Hands-On trên AWS Management Console**, trình mô phỏng luồng trực quan **Step Functions Workflow Studio Simulator**, và chuẩn bị đóng gói sang **Terraform IaC**.

> [!TIP]
> **Điểm dừng thực tế trên Live AWS (Sync: 2026-12-17):** Toàn bộ hạ tầng từ **Bước 1 → Bước 9.2** (S3, CloudFront OAC, MediaConvert ABR Templates, DynamoDB, SNS, SQS + DLQ, MediaInfo Layer, 14/14 Lambda Functions, 3/3 Step Functions JSONata State Machines, S3 Event Notifications và 2 EventBridge Rules) **đã triển khai hoàn tất & xác thực khớp 100% (`✅`)**. Hệ thống đã nối thông toàn tuyến, sẵn sàng chạy **Bước 10 (Checkpoint 3 — Test End-to-End)**.

---

## Mục lục

1. [Tổng quan kiến trúc & Mục tiêu thiết kế](#1-tổng-quan-kiến-trúc--mục-tiêu-thiết-kế)
2. [Sơ đồ luồng End-to-End (Mermaid)](#2-sơ-đồ-luồng-end-to-end-mermaid)
3. [Cấu trúc Repository](#3-cấu-trúc-repository)
4. [Tiến độ triển khai & Kết quả Audit Live AWS](#4-tiến-độ-triển-khai--kết-quả-audit-live-aws)
5. [Ghi chú Kỹ thuật & Bảo mật từ Live Audit](#5-ghi-chú-kỹ-thuật--bảo-mật-từ-live-audit)
6. [Hướng dẫn nhanh (Simulator & Hands-On Guide)](#6-hướng-dẫn-nhanh-simulator--hands-on-guide)

---

## 1. Tổng quan kiến trúc & Mục tiêu thiết kế

Hệ thống tự động hóa trọn vòng đời xử lý Video on Demand theo hướng sự kiện (**Event-Driven Serverless Pipeline**) được chia làm **3 AWS Step Functions State Machines** độc lập liên kết qua `guid` (`UUID v4`):

1. **Ingest (`vod-dev-ingest`):** Nhận sự kiện upload video (`.mp4`, `.mov`, `.m4v`, `.mpg`, `.m2ts`) hoặc file cấu hình `.json` từ Source S3 → kiểm tra hợp lệ → trích xuất metadata kỹ thuật trực tiếp qua S3 Presigned HTTPS URL bằng **MediaInfo CLI 26.10 (`libcurl`)** → khởi tạo bản ghi DynamoDB → gửi thông báo SNS → kích hoạt workflow Processing.
2. **Processing (`vod-dev-processing`):** Phân tích độ phân giải video nguồn để tự động chọn thang ABR HLS phù hợp (`720p` 4 rungs, `1080p` 5 rungs, hoặc `2160p` 6 rungs) → đi qua các nhánh bảo vệ cấu hình (`EncodingProfileCheck`, `AcceleratedTranscodingCheck`, `FrameCaptureCheck`) → gửi job tới endpoint vùng của **AWS Elemental MediaConvert** kèm `ClientRequestToken = guid` (idempotent) và `UserMetadata: {"guid": ..., "workflow": "vod-dev"}`.
3. **Publishing (`vod-dev-publishing`):** Khi MediaConvert hoàn tất, **Amazon EventBridge** bắt sự kiện `COMPLETE` kích hoạt workflow Publishing → đối chiếu DynamoDB và sinh URL phát HLS qua **Amazon CloudFront (OAC)** → tùy chọn gắn thẻ lưu trữ lạnh S3 Glacier / đăng ký MediaPackage VOD → cập nhật trạng thái `Complete` vào DynamoDB → đẩy kết quả ra **SQS** và gửi email qua **SNS**. Mọi lỗi ở bất kỳ mắt xích nào đều quy tụ về **`vod-dev-error-handler`**.

### Hai nguyên tắc cốt lõi xuyên suốt dự án

- **Bảo vệ tối đa ngân sách `dev` (Cost Protection — bảo vệ \$104 credit):**
  - Khóa `AcceleratedTranscoding = DISABLED` ở cả cấp Job Template lẫn State Machine (tránh nhân 2–4x chi phí transcode).
  - Giữ `ArchiveSource = DISABLED` trong quá trình thử nghiệm để tránh phí lưu trữ tối thiểu 90–180 ngày của S3 Glacier / Deep Archive; giữ `EnableMediaPackage = false` ở Chặng 1–3.
  - Dùng DynamoDB **`PAY_PER_REQUEST`** (chi phí idle = \$0), SQS Long Polling `20s`, Step Functions `Standard` với **`Logging = OFF`** (tận dụng lịch sử thực thi 90 ngày có sẵn trên Console mà không tốn phí CloudWatch Logs ingestion), và CloudFront **`Pay-as-you-go`** tắt WAF cố định (~\$14/tháng) trong giai đoạn `dev`.
- **Bảo mật Least-Privilege & Chuẩn AWS Media Services:**
  - **Zero `*FullAccess`:** Toàn bộ **18+ IAM Roles** (MediaConvert, 14 Lambdas, 3 Step Functions, 2 EventBridge Target Roles) đều có `0` managed policies, chỉ dùng inline policy khóa chặt tới từng ARN tài nguyên; quyền `iam:PassRole` bắt buộc đính kèm điều kiện `iam:PassedToService`, và mọi Service Role đều chống **Confused Deputy** bằng cặp điều kiện `aws:SourceAccount` + `aws:SourceArn`.
  - **Tách biệt hoàn toàn 2 S3 Buckets (`Source` & `Destination`):** Triệt tiêu rủi ro vòng lặp kích hoạt đệ quy vô tận; cả hai bật `BucketOwnerEnforced` (tắt ACL), khóa 4/4 cờ `BlockPublicAccess`, mã hóa `SSE-S3` + Bucket Key và chặn `SSE-C`. Destination S3 chỉ mở quyền đọc duy nhất cho CloudFront Distribution của project thông qua **Origin Access Control (`sigv4`, `always`)**.
  - **Đồng bộ ABR HLS Ladder:** Toàn bộ **15/15 rungs** trên 3 MediaConvert Job Templates đồng nhất `TimecodeConfig = ZEROBASED`, `SegmentLength = 6s`, `GOP = 2 Seconds`, `H.264 High Profile + CABAC` (kể cả ở rung thấp `540p`/`360p`/`270p`), và chế độ `QVBR` giúp chuyển đổi chất lượng mượt không giật khung hình.

---

## 2. Sơ đồ luồng End-to-End (Mermaid)

```mermaid
flowchart TD
    subgraph IngestLayer["1. Lớp Ingest (S3 Event & SFN vod-dev-ingest)"]
        S3Src["Amazon S3 Source Bucket (vod-dev-source)"]
        LTrig["Lambda: vod-dev-step-functions-trigger (Sinh guid UUID v4)"]
        LInVal["Lambda: vod-dev-input-validate (VideoFile / MetadataFile)"]
        LMi["Lambda: vod-dev-mediainfo (Layer MediaInfo 26.10 + libcurl)"]
        LDdb1["Lambda: vod-dev-dynamo-update (workflowStatus = Ingest)"]
        CSns1{"Choice: enableSns?"}
        LSns1["Lambda: vod-dev-sns-publish (Topic vod-dev-ingest)"]
        LProcExec["Lambda: vod-dev-process-execute"]

        S3Src -->|"s3:ObjectCreated:* (5 suffixes)"| LTrig
        LTrig -->|"StartExecution"| LInVal
        LInVal --> LMi --> LDdb1 --> CSns1
        CSns1 -->|"true"| LSns1 --> LProcExec
        CSns1 -->|"false"| LProcExec
    end

    subgraph ProcessLayer["2. Lớp Processing & Transcode (SFN vod-dev-processing & MediaConvert)"]
        LProf["Lambda: vod-dev-profiler (Chọn 720p / 1080p / 2160p)"]
        CGuards{"Choice Guards: Profile, Accel=DISABLED, FrameCapture"}
        LEnc["Lambda: vod-dev-encode-submit (CreateJob + ClientRequestToken)"]
        LDdb2["Lambda: vod-dev-dynamo-update (Lưu encodeJobId)"]
        MC["AWS Elemental MediaConvert (ABR HLS: GOP 2s, Segment 6s, QVBR)"]
        EB{"Amazon EventBridge (default bus: workflow = vod-dev)"}

        LProcExec -->|"StartExecution"| LProf
        LProf --> CGuards --> LEnc --> LDdb2
        LEnc -->|"Regional Endpoint"| MC
        MC -->|"Job State Change"| EB
    end

    subgraph PublishLayer["3. Lớp Publishing & Phân phối (SFN vod-dev-publishing & CloudFront)"]
        LPubTrig["Lambda: vod-dev-publish-trigger"]
        LOutVal["Lambda: vod-dev-output-validate (Ánh xạ HLS URL)"]
        COpt{"Choices: ArchiveSource & MediaPackage VOD"}
        LDdb3["Lambda: vod-dev-dynamo-update (workflowStatus = Complete)"]
        LSqs["Lambda: vod-dev-sqs-publish (Queue vod-dev-output + DLQ)"]
        LSns2["Lambda: vod-dev-sns-publish (Topic vod-dev-publish)"]
        S3Dest["Amazon S3 Destination Bucket (Private + OAC Policy)"]
        CF["Amazon CloudFront CDN (OAC sigv4 + CORS & Security Headers)"]

        EB -->|"status = COMPLETE"| LPubTrig
        LPubTrig -->|"StartExecution"| LOutVal
        LOutVal --> COpt --> LDdb3 --> LSqs --> LSns2
        MC -->|"Ghi HLS .m3u8 & .ts"| S3Dest
        S3Dest -->|"OAC GetObject"| CF
    end

    subgraph ErrorLayer["Giám sát & Xử lý lỗi tập trung"]
        LErr["Lambda: vod-dev-error-handler (DynamoDB ERROR + SNS vod-dev-error)"]
        DDB[("Amazon DynamoDB: vod-dev-jobs (PK: guid)")]
    end

    EB -->|"status = ERROR"| LErr
    LInVal -.->|"Catch States.ALL"| LErr
    LMi -.->|"Catch States.ALL"| LErr
    LEnc -.->|"Catch States.ALL"| LErr
    LOutVal -.->|"Catch States.ALL"| LErr
    LDdb1 -.-> DDB
    LDdb2 -.-> DDB
    LDdb3 -.-> DDB
    LErr -.-> DDB
```

---

## 3. Cấu trúc Repository

```text
video-processing-platform/
├── README.md                                   # Trang tổng quan kiến trúc, tiến độ Live AWS & hướng dẫn nhanh
├── AGENTS.md                                   # Quy tắc ngữ cảnh AWS project & chuẩn thuật ngữ
├── .gitignore                                  # Quy tắc loại trừ file build (.zip), media mẫu & *.local.json
├── docs/
│   ├── console-hands-on-guide.md               # Hướng dẫn triển khai từng bước trên AWS Console (Chặng 1 -> 4)
│   └── vod-workflow-simulator.html             # Trình mô phỏng tương tác Step Functions Workflow Studio (HTML độc lập)
├── layers/
│   └── mediainfo/
│       └── Dockerfile                          # Multi-stage build MediaInfo CLI 26.10 + libcurl trên Amazon Linux 2023
├── lambdas/                                    # 14 hàm AWS Lambda (Python 3.12, x86_64) — 100% khớp byte-for-byte với AWS
│   ├── vod-dev-step-functions-trigger/
│   ├── vod-dev-input-validate/
│   ├── vod-dev-mediainfo/
│   ├── vod-dev-dynamo-update/
│   ├── vod-dev-sns-publish/
│   ├── vod-dev-process-execute/
│   ├── vod-dev-profiler/
│   ├── vod-dev-encode-submit/
│   ├── vod-dev-publish-trigger/
│   ├── vod-dev-output-validate/
│   ├── vod-dev-archive-source/
│   ├── vod-dev-mediapackage-assets/
│   ├── vod-dev-sqs-publish/
│   └── vod-dev-error-handler/
└── stepfunctions/                              # 3 định nghĩa State Machine ASL (QueryLanguage: JSONata, Standard)
    ├── vod-dev-ingest.asl.json                 # 8 states — Ingest workflow
    ├── vod-dev-processing.asl.json             # 12 states — Processing workflow
    └── vod-dev-publishing.asl.json             # 13 states — Publishing workflow
```

### 3.1. Chi tiết 14 AWS Lambda Functions (`python3.12`, `x86_64`)

Mọi hàm trên AWS đều khớp **100% byte-for-byte** với mã nguồn trong `lambdas/` và tuân thủ phân tầng **`Lambda Timeout < Step Functions TimeoutSeconds`**:

| # | Tên hàm & Mã nguồn | Tầng / Luồng | RAM / Timeout (vs SFN) | Quyền IAM Least-Privilege chính (`vod-dev-*-role`) | Nhiệm vụ chính |
|---|---|---|---|---|---|
| 1 | [`vod-dev-step-functions-trigger`](./lambdas/vod-dev-step-functions-trigger/lambda_function.py) | S3 Trigger | `128 MB` / `15s` (Async) | `states:StartExecution` (`vod-dev-ingest`) | Nhận sự kiện S3 `ObjectCreated`, sinh `guid` (`uuid4`) và khởi chạy `vod-dev-ingest` |
| 2 | [`vod-dev-input-validate`](./lambdas/vod-dev-input-validate/lambda_function.py) | Ingest | `128 MB` / `10s` (`< 30s`) | `s3:GetObject`, `s3:ListBucket` (Source S3) | Hợp nhất cấu hình mặc định từ `ENV` hoặc file `.json` (`MetadataFile`), kiểm tra `HeadObject` |
| 3 | [`vod-dev-mediainfo`](./lambdas/vod-dev-mediainfo/lambda_function.py) | Ingest (+Layer) | `256 MB` / `60s` (`< 90s`, subproc `45s`) | `s3:GetObject` (Source S3 `/*`) | Tạo S3 Presigned URL (15 phút) và chạy `/opt/bin/mediainfo --Output=JSON` qua `libcurl` |
| 4 | [`vod-dev-dynamo-update`](./lambdas/vod-dev-dynamo-update/lambda_function.py) | Dùng chung (3 SFN) | `128 MB` / `15s` (`< 30s`) | `dynamodb:{Get,Put,Update}Item` (`vod-dev-jobs`) | Chuyển đổi `float -> Decimal` và upsert toàn bộ thuộc tính khác `null` theo khóa `guid` |
| 5 | [`vod-dev-sns-publish`](./lambdas/vod-dev-sns-publish/lambda_function.py) | Ingest & Publishing | `128 MB` / `15s` (`< 30s`) | `sns:Publish` (`vod-dev-ingest`, `vod-dev-publish`) | Gửi tóm tắt JSON trạng thái `Ingest` hoặc `Complete` kèm link phát HLS tới SNS |
| 6 | [`vod-dev-process-execute`](./lambdas/vod-dev-process-execute/lambda_function.py) | Ingest | `128 MB` / `15s` (`< 30s`) | `states:StartExecution` (`vod-dev-processing`) | Chuyển tiếp `guid` và metadata sang State Machine `vod-dev-processing` |
| 7 | [`vod-dev-profiler`](./lambdas/vod-dev-profiler/lambda_function.py) | Processing | `128 MB` / `15s` (`< 30s`) | Chỉ quyền CloudWatch Logs của hàm | Chọn template `720p`/`1080p`/`2160p` không vượt độ phân giải gốc, nhận diện `isPortrait` & `hasAudio` |
| 8 | [`vod-dev-encode-submit`](./lambdas/vod-dev-encode-submit/lambda_function.py) | Processing | `128 MB` / `30s` (`< 45s`) | `mediaconvert:{CreateJob,GetJobTemplate}` (`vod-dev-*`), `iam:PassRole` (`PassedToService`) | Nạp template, ghi đè S3 input/output `<guid>/hls/`, xử lý không âm thanh/thumbnail, nộp job idempotent |
| 9 | [`vod-dev-publish-trigger`](./lambdas/vod-dev-publish-trigger/lambda_function.py) | EventBridge Trigger | `128 MB` / `15s` (Async) | `states:StartExecution` (`vod-dev-publishing`) | Trích `guid`, `jobId`, `outputGroupDetails` từ sự kiện MediaConvert `COMPLETE` để gọi Publishing |
| 10 | [`vod-dev-output-validate`](./lambdas/vod-dev-output-validate/lambda_function.py) | Publishing | `128 MB` / `20s` (`< 30s`) | `dynamodb:GetItem` (`vod-dev-jobs`), `mediaconvert:GetJob` | Ghép dữ liệu DynamoDB với đường dẫn playlist `.m3u8` và ánh xạ sang URL HTTPS CloudFront |
| 11 | [`vod-dev-archive-source`](./lambdas/vod-dev-archive-source/lambda_function.py) | Publishing (Opt) | `128 MB` / `15s` (`< 30s`) | `s3:PutObjectTagging` (Source S3 `/*`) | Gắn S3 Object Tag `archive=GLACIER` hoặc `DEEP_ARCHIVE` khi bật lưu trữ lạnh |
| 12 | [`vod-dev-mediapackage-assets`](./lambdas/vod-dev-mediapackage-assets/lambda_function.py) | Publishing (Opt) | `128 MB` / `20s` (`< 30s`) | `mediapackage-vod:{CreateAsset,DescribeAsset}`, `iam:PassRole` | Đăng ký HLS asset vào MediaPackage VOD Packaging Group (dành cho Chặng 4) |
| 13 | [`vod-dev-sqs-publish`](./lambdas/vod-dev-sqs-publish/lambda_function.py) | Publishing (Opt) | `128 MB` / `15s` (`< 30s`) | `sqs:SendMessage` (`vod-dev-output`) | Đẩy toàn bộ metadata đầu ra của job hoàn tất vào hàng đợi `vod-dev-output` |
| 14 | [`vod-dev-error-handler`](./lambdas/vod-dev-error-handler/lambda_function.py) | Catch & EventBridge | `128 MB` / `15s` (`< 30s`) | `dynamodb:UpdateItem` (`vod-dev-jobs`), `sns:Publish` (`vod-dev-error`) | Chuẩn hóa lỗi từ SFN `Catch` hoặc EventBridge `ERROR`, lưu vào DynamoDB và gửi cảnh báo SNS |

### 3.2. MediaInfo Lambda Layer ([`layers/mediainfo/Dockerfile`](./layers/mediainfo/Dockerfile))

- Biên dịch từ mã nguồn **MediaInfo CLI `26.10`** trực tiếp trên container **`amazonlinux:2023`** (`linux/amd64`) với cờ `--with-libcurl` (dùng `dnf install --allowerasing` để thay `curl-minimal` bằng `libcurl-devel` đầy đủ).
- Cho phép Lambda `vod-dev-mediainfo` đọc chỉ phần header container qua HTTP Range trên S3 Presigned HTTPS URL mà **không phải tải toàn bộ file video nặng hàng GB về `/tmp`**.
- Gói zip xuất ra (`layers/mediainfo/mediainfo-layer.zip`, bị `.gitignore` đối với `*.zip`) nặng `4,193,927` bytes (~`4.0 MB`), khớp **100% SHA-256** với `vod-dev-mediainfo-layer:1` trên AWS.

### 3.3. Step Functions JSONata Definitions (`stepfunctions/`)

Cả 3 State Machines đều dùng cú pháp **`QueryLanguage: "JSONata"`** hiện đại (`{% $states.input %}`, `{% $states.result.Payload %}`), loại **`STANDARD`**, tích hợp `Retry` exponential backoff kèm `JitterStrategy: "FULL"` và `Catch` (`States.ALL` → `ErrorHandler` → `WorkflowFailed`):

- [`stepfunctions/vod-dev-ingest.asl.json`](./stepfunctions/vod-dev-ingest.asl.json) (**8 states**): `InputValidate` → `MediaInfo` → `DynamoUpdate` → `SnsChoice` (`SnsPublish`) → `ProcessExecute` (+ `ErrorHandler` → `WorkflowFailed`).
- [`stepfunctions/vod-dev-processing.asl.json`](./stepfunctions/vod-dev-processing.asl.json) (**12 states**): `Profiler` → `EncodingProfileCheck` (`CustomJobTemplate` / `MissingJobTemplate`) → `AcceleratedTranscodingCheck` (`StandardTranscoding`) → `FrameCaptureCheck` (`SkipFrameCapture`) → `EncodeJobSubmit` → `DynamoUpdate` (+ `ErrorHandler` → `WorkflowFailed`).
- [`stepfunctions/vod-dev-publishing.asl.json`](./stepfunctions/vod-dev-publishing.asl.json) (**13 states**): `OutputValidate` → `ArchiveChoice` (`ArchiveSource`) → `MediaPackageChoice` (`MediaPackageAssets`) → `DynamoUpdate` → `SqsChoice` (`SqsPublish`) → `SnsChoice` (`SnsPublish`) → `PublishComplete` (+ `ErrorHandler` → `WorkflowFailed`).

*(Các bản điền sẵn Project ID thực tế tại máy trạm dùng đuôi `*.asl.local.json` và đã được chặn tự động trong [`.gitignore`](./.gitignore)).*

---

## 4. Tiến độ triển khai & Kết quả Audit Live AWS

Bảng tổng hợp đối chiếu trực tiếp giữa mã nguồn repository và trạng thái tài nguyên thực tế trên AWS project (`<PROJECT_ID>`, selected Region `ap-southeast-1`, ngày kiểm tra `2026-12-17`):

| Chặng | Bước | Trạng thái | Kết quả xác thực trên Live AWS (`ap-southeast-1` & Global) |
|---|---|---|---|
| **Chặng 1:** Lưu trữ, CDN & Transcode | **Bước 1:** 2 S3 Buckets | ✅ Hoàn tất | `vod-dev-source-<PROJECT_ID>` & `vod-dev-destination-<PROJECT_ID>` (`General purpose`, `BucketOwnerEnforced`, 4/4 Block Public Access, `SSE-S3` + Bucket Key, chặn `SSE-C`, tắt Versioning/Object Lock/Lifecycle trong `dev`) |
| **Chặng 1** | **Bước 2.1–2.4:** CloudFront + OAC + CORS + Behaviors | ✅ Hoàn tất | Distribution `<CLOUDFRONT_DIST_ID>` (`vod-dev-cdn`, `https://<CLOUDFRONT_DOMAIN>`, `Deployed`, `Pay-as-you-go`, `PriceClass_All`, `http2`, IPv6); OAC `<CLOUDFRONT_OAC_ID>` (`sigv4`, `always`); Policy `vod-dev-cors-security-headers` (`<RESPONSE_HEADERS_POLICY_ID>`); 3 Behaviors (`0: *.m3u8` compress, `1: *.mpd` compress, `2: Default (*)` no-compress); Destination S3 Bucket Policy khóa `AWS:SourceArn` |
| **Chặng 1** | **Bước 3:** MediaConvert Role & 3 Job Templates | ✅ Hoàn tất | `vod-dev-mediaconvert-role` (`0` managed policies, inline S3 read/write tách biệt, Trust khóa `SourceAccount` + `SourceArn` `queues/Default`); 3 Custom Templates (`720p` 4 rungs, `1080p` 5 rungs, `2160p` 6 rungs — 15/15 rungs chuẩn `ZEROBASED`, `Acceleration: DISABLED`, HLS `6s`, `H.264 High + CABAC`, `QVBR`, `GOP = 2s`, `AAC 48kHz`) |
| **Chặng 1** | **Bước 4:** Checkpoint 1 (Manual Transcode & CDN) | ✅ Hoàn tất | Job `<TEST_JOB_ID>` (`vod-dev-720p-hls`) `COMPLETE` sau `6s`; `17` objects tại `test-01/sample.m3u8` phát thực tế `HTTP 200 OK` qua CloudFront kèm đủ CORS & Security headers |
| **Chặng 2:** Dữ liệu, Messaging & Compute | **Bước 5–6:** DynamoDB, 3 SNS Topics & 2 SQS Queues | ✅ Hoàn tất | DynamoDB `vod-dev-jobs` (`ACTIVE`, `PAY_PER_REQUEST`, PK `guid`); 3 Standard SNS topics (`vod-dev-ingest`, `publish`, `error` — cả 3 đều có `1` email subscription `Confirmed`); SQS `vod-dev-output` (`20s` long polling, `SSE-SQS`, Redrive `maxReceiveCount: 3` → `vod-dev-output-dlq`) |
| **Chặng 2** | **Bước 7.1:** MediaInfo Lambda Layer | ✅ Hoàn tất | `vod-dev-mediainfo-layer:1` (`python3.12`, `x86_64`, `4,193,927` bytes — khớp **100% SHA-256** với gói build Docker local, gắn riêng cho `vod-dev-mediainfo`) |
| **Chặng 2** | **Bước 7.2:** 14 Lambda Functions & 14 IAM Roles | ✅ Hoàn tất | Cả **14/14** hàm `Active`, khớp **100% byte-for-byte** với `lambdas/*/lambda_function.py`, đủ biến môi trường; **14/14** IAM Roles `0` managed policies, khóa chặt ARN; Checkpoint 2 (`input-validate` → `mediainfo` → `profiler`) passed |
| **Chặng 3:** Tự động hóa Orchestration | **Bước 8.1–8.2:** 3 SFN Roles & 3 State Machines | ✅ Hoàn tất | 3 Roles `vod-dev-{ingest,processing,publishing}-sfn-role` khóa `SourceAccount` + `SourceArn`; 3 State Machines `ACTIVE` (`STANDARD`, `JSONata`, `Logging: OFF`) khớp **100% ASL JSON** với `stepfunctions/*.asl.json` |
| **Chặng 3** | **Bước 9.1:** S3 Event Notifications | ✅ Hoàn tất | Đủ **5/5** suffix rules (`.mp4`, `.mov`, `.m4v`, `.mpg`, `.m2ts`) trên `vod-dev-source-<PROJECT_ID>` → `vod-dev-step-functions-trigger` (kèm Resource-based Policy khóa `SourceAccount` + `SourceArn`; Destination bucket có `0` notifications) |
| **Chặng 3** | **Bước 9.2:** Amazon EventBridge Rules | ✅ Hoàn tất | Đủ **2/2** rules `ENABLED` trên `default` bus (`vod-dev-mediaconvert-complete` → `vod-dev-publish-trigger`, `vod-dev-mediaconvert-error` → `vod-dev-error-handler`) ủy quyền qua 2 EventBridge Target IAM Execution Roles riêng biệt |
| **Chặng 3** | **Bước 10:** Checkpoint 3 (Test End-to-End) | ⬜ Bước tiếp theo | `0` SFN executions, `0` items trong `vod-dev-jobs`, `0` messages trong `vod-dev-output` — toàn bộ mắt xích 1 → 9.2 đã thông suốt, sẵn sàng upload video test tự động! |
| **Chặng 4:** Mở rộng & IaC | **Bước 11–12:** MediaPackage VOD, Archive & Terraform | ⬜ Chưa triển khai | `0` MediaPackage VOD Packaging Groups/Assets, `0` Secrets Manager secrets, `0` S3 Lifecycle rules, chưa khởi tạo thư mục `infra/` |

---

## 5. Ghi chú Kỹ thuật & Bảo mật từ Live Audit

Các điểm chi tiết được ghi nhận trực tiếp trong quá trình kiểm toán cấu hình thực tế trên AWS:

1. **Cơ chế ủy quyền EventBridge (Bước 9.2) & Hiển thị trên Lambda Console:**
   - Hai rule `vod-dev-mediaconvert-complete` và `vod-dev-mediaconvert-error` trên AWS được cấu hình ủy quyền qua **EventBridge Target IAM Execution Roles** (`service-role/Amazon_EventBridge_Invoke_Lambda_*`, khóa chặt `aws:SourceAccount` và `aws:SourceArn` của từng rule) thay vì gắn Resource-based Policy trên Lambda.
   - *Lưu ý khi xem Console:* Với cơ chế Target Execution Role, mục `Function overview → Triggers` bên trong Lambda Console của `vod-dev-publish-trigger` và `vod-dev-error-handler` sẽ không vẽ biểu tượng EventBridge; đây là hành vi giao diện bình thường — kiểm tra kết nối tại **`Amazon EventBridge → Rules → Targets`**.
2. **Ràng buộc tiền tố `vod-dev-*` cho Custom Job Template & Placeholder Chặng 4:**
   - Inline policy của `vod-dev-encode-submit-role` khóa quyền `mediaconvert:GetJobTemplate` vào `jobTemplates/vod-dev-*` và khóa `iam:PassRole` vào `vod-dev-mediaconvert-role` (`iam:PassedToService = "mediaconvert.amazonaws.com"`). Khi thử nghiệm truyền `jobTemplate` tùy chỉnh qua `MetadataFile` ở Bước 11, tên template vẫn phải bắt đầu bằng **`vod-dev-`**.
   - Hàm `vod-dev-mediapackage-assets` hiện đặt `MEDIAPACKAGE_SOURCE_ROLE_ARN=""` (an toàn tuyệt đối khi `ENABLE_MEDIA_PACKAGE="false"`). Trước khi bật MediaPackage VOD ở Bước 11.4, cần điền ARN của `vod-dev-mediapackage-source-role` vào biến môi trường này.
3. **CloudFront Compression, CORS Preflight `OPTIONS` & Viewer TLS:**
   - **Ngưỡng nén tự động:** CloudFront nén Gzip/Brotli tự động cho `.m3u8`/`.mpd` từ `1,000 B` – `10 MB` (playlist test ngắn `< 1 KB` trả nguyên bản, playlist thực tế `>= 1 KB` tự động được nén).
   - **Hành vi `OPTIONS` Preflight:** Các trình phát HLS/DASH tiêu chuẩn gọi `GET`/`HEAD` (Simple CORS request) nhận `HTTP 200 OK` mượt mà. Gửi trực tiếp `OPTIONS` hiện nhận `HTTP 403` từ S3 OAC (dù CloudFront vẫn trả đủ `Access-Control-Allow-*` nhờ `OriginOverride: true`) vì S3 tắt Bucket CORS và `OriginRequestPolicy: None` chuyển `OPTIONS` xuống S3. Nếu về sau trình phát gửi header tùy chỉnh như `Authorization` kích hoạt XHR preflight, chỉ cần gắn thêm CloudFront Function ở `viewer-request` trả `204 No Content` ngay tại Edge.
   - **Tỷ lệ khung hình Video dọc (`Portrait`):** Clip test `sample.mp4` (`576×1024`) ở chế độ mặc định kéo giãn thành `16:9` ở Checkpoint 1; trong pipeline tự động, có thể đặt `PORTRAIT_SCALING_FIT="true"` trên `vod-dev-encode-submit` để tự chuyển sang `FIT_NO_UPSCALE`.
4. **Checklist Hardening khi đóng gói sang Terraform (`prod` & Bước 12):**
   - Khai báo `aws_cloudwatch_log_group` với `retention_in_days = 7` hoặc `14` cho `dev` (3 log groups tạo từ Checkpoint 2 hiện đang ở mặc định `Never expire`).
   - Thêm S3 Lifecycle rule `AbortIncompleteMultipartUpload` (`7` ngày — miễn phí) trên cả 2 buckets; khi lên `prod` bổ sung bucket policy bắt buộc TLS (`aws:SecureTransport`), bật Source S3 Versioning, DynamoDB PITR + Deletion Protection, mã hóa KMS cho S3/SNS/SQS/Logs, gắn Custom Domain + ACM (`TLSv1.2_2021`+) + WAF rate-based rules trên CloudFront, và thêm EventBridge rule giám sát `aws.states` (`FAILED`/`TIMED_OUT`/`ABORTED`).

---

## 6. Hướng dẫn nhanh (Simulator & Hands-On Guide)

### 6.1. Mở trình mô phỏng tương tác Workflow Studio Simulator

File [`docs/vod-workflow-simulator.html`](./docs/vod-workflow-simulator.html) là ứng dụng HTML/JS độc lập (không cần cài đặt server hay kết nối AWS), mô phỏng chính xác 100% cấu trúc 3 State Machines `JSONata` và tiến độ Live AWS hiện tại:

- Mở trực tiếp file `docs/vod-workflow-simulator.html` trên trình duyệt (Chrome, Edge, Firefox, Safari) hoặc chạy lệnh trên Windows PowerShell:
  ```powershell
  Start-Process .\docs\vod-workflow-simulator.html
  ```
- **Tính năng nổi bật trên Simulator:**
  - Chuyển đổi trực quan giữa 4 đồ thị: **Toàn bộ Pipeline**, **`1. vod-dev-ingest`**, **`2. vod-dev-processing`**, và **`3. vod-dev-publishing`**.
  - Thử nghiệm đủ kịch bản: video dọc `576×1024` (`720p`), `1080p`, `4K 2160p`, file lỗi không có Video track (`Catch States.ALL`), sự kiện MediaConvert `COMPLETE` vs `ERROR` qua EventBridge (Bước 9.2 `✅`), chế độ `VideoFile` vs `MetadataFile (.json)`, cùng các nhánh `Choice` (`enableSns`, `enableSqs`, `frameCapture`, `Archive`, `MediaPackage`).
  - Bấm vào bất kỳ node nào để kiểm tra **Input / Output JSON**, bản ghi **`vod-dev-jobs` trên DynamoDB** cập nhật theo thời gian thực, và **Timeline** từng bước.

### 6.2. Thực hành theo Hands-On Guide & Chạy Bước 10 (Test End-to-End)

1. Xem hướng dẫn chi tiết từng bước tại **[`docs/console-hands-on-guide.md`](./docs/console-hands-on-guide.md)**.
2. **Thực hiện ngay Bước 10 (Checkpoint 3):**
   - Upload một file video `.mp4` ngắn (10–20 giây, tên chữ thường không dấu cách, ví dụ `clip-e2e.mp4`) vào `vod-dev-source-<PROJECT_ID>` tại selected Region `ap-southeast-1`.
   - Theo dõi chuỗi tự động hoàn toàn: **S3 Event** → **`vod-dev-ingest` (`Succeeded`)** → **`vod-dev-processing` (`Succeeded`)** → **MediaConvert (`Complete`)** → **EventBridge** → **`vod-dev-publishing` (`Succeeded`)** → kiểm tra bản ghi DynamoDB `vod-dev-jobs`, message trong SQS `vod-dev-output`, email SNS `vod-dev-publish` và mở URL `https://<CLOUDFRONT_DOMAIN>/<guid>/hls/clip-e2e.m3u8` phát thử!
3. **Build lại MediaInfo Layer bằng Docker (nếu cần):**
   ```powershell
   cd layers/mediainfo
   docker build --target export --output type=local,dest=. .
   ```

### 6.3. Quy ước Sanitization (Bảo mật thông tin Project trên Git)

Toàn bộ tài liệu và mã nguồn được theo dõi bởi Git tuyệt đối không lưu ID thật hay email cá nhân, thay thế thống nhất bằng các biến giữ chỗ:

| Placeholder | Ý nghĩa |
|---|---|
| `<PROJECT_ID>` | Mã AWS Project ID gồm 12 chữ số |
| `<CLOUDFRONT_DIST_ID>` | ID của CloudFront Distribution (`vod-dev-cdn`) |
| `<CLOUDFRONT_DOMAIN>` | Tên miền phân phối `*.cloudfront.net` |
| `<CLOUDFRONT_OAC_ID>` | ID của CloudFront Origin Access Control kết nối Destination S3 |
| `<RESPONSE_HEADERS_POLICY_ID>` | ID của Custom Response Headers Policy (`vod-dev-cors-security-headers`) |
| `<TEST_JOB_ID>` | ID của MediaConvert Job kiểm thử ở Checkpoint 1 |
