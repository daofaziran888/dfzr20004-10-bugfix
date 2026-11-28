# 内河航运调度中心

船东、船长和调度员共同编排航次计划、过闸排班与货物周转，按同一份运单完成从装港到卸港的全程跟踪。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 船舶登记 | `vessel` | 船舶 | 船名、船舶类型、载重吨位 |
| 船员调配 | `crew` | 船员 | 船员姓名、适任证书、在船职务 |
| 航线编排 | `route` | 航线 | 起点港、终点港、航程公里 |
| 航次计划 | `voyage` | 航次 | 航次编号、计划开航、预计到达 |
| 过闸排班 | `lock_booking` | 过闸申请 | 船闸名称、申请通过时间、排队序号 |
| 货物运单 | `cargo_manifest` | 运单 | 货物品名、托运重量、装货港 |
| 配载方案 | `load_plan` | 配载计划 | 装载顺序、舱位分配、稳性校验 |
| 燃油补给 | `fuel_supply` | 加油记录 | 油品标号、加油数量、补给港口 |
| 港口泊位 | `port_berth` | 泊位 | 泊位编号、靠泊能力、当前占用 |
| 水位监测 | `water_gauge` | 水位记录 | 监测站点、当前水位、警戒水位 |
| 气象预警 | `weather_alert` | 预警通知 | 预警类型、影响航段、预警等级 |
| 货损记录 | `cargo_damage` | 货损报告 | 货损品名、损毁程度、发现时间 |
| 船舶维保 | `maintenance` | 维保记录 | 维保项目、维保周期、上次维保日 |
| 规费结算 | `toll_fee` | 规费账单 | 费用类型、计费标准、应缴金额 |
| 航迹追踪 | `ais_track` | 位置报告 | 经度、纬度、航速节 |
| 航行事件 | `incident_log` | 事件日志 | 事件类型、发生航段、涉事船舶 |
| 卸货交接 | `discharge` | 卸货单 | 卸货港口、收货单位、实卸重量 |
| 分批结算 | `settlement` | 结算申请 | 结算批次、可核销吨数、已核销吨数、尚待核吨数 |
| 禁限航管理 | `season_ban` | 禁限航令 | 禁航河段、禁航原因、开始时间 |

## 计重与装卸核验

- **重量一律按吨计重**：登记弹窗里的 `100 吨`、`4,500` 这类表单写法在登记时转成
  `100`、`4500`；原来用数值保存的运单和卸货单仍按吨保留（`4500`、`4495`）。
  公斤、千克、kg 折算成吨。
- **缺重量不是 0 吨**：卸货交接的实卸重量可以留空/填「待称」先登记，登记后标记
  `待称`；执行 `完成交接` 时会先校验重量，缺重量或无法解析的单据不生效、
  留在 `待确认` 待核，不会被按 0 吨签收。补称走 `POST /api/discharge/{id}/weight`。
- **成功签收/交接回传本次吨数**：动作接口返回 `weight`、`confirmed_weight`
  （卸货交接还会带 `certificate`）。
- **装卸核验**：`GET /api/manifest/{id}/verification`（别名
  `/api/cargo_manifest/{id}/verification`、`/api/pipeline/manifest/{id}/delivery-check`）
  只按关联本票、状态为 `待确认/已确认` 的交接回执计算实卸和余量；待称交接不计入
  实卸、单独列入 `待核交接单`，且不会因此判为核平。
- **装卸核验凭证**：每次核验签发或复用一张 `VCHK-*` 凭证，固定记录
  `纳入了交接单`（`included_discharge_ids`）、纳入说明、实卸、余量、待核单数和
  是否核平。`GET /api/manifest/{id}/certificate` 取最新凭证，
  `/certificates` 取历史快照。

## 分批结算

- 结算申请凭装卸核验凭证确认本次可核销吨数：`POST /api/settlement/manifest/{id}/apply`
  只纳入凭证里尚未被其他批次占用的已提交交接单。
- **同一张交接单的重量不能重复核销**：`办理中`/`已办结` 的批次占用交接单；
  第二张批次分不到重量时仍可登记，状态记 `待核` 并写明「尚未核销」。
- 运单视角：`GET /api/settlement/manifest/{id}` 返回凭证、`可核销吨数`、
  `已核销吨数`、`办理中吨数`、`尚待核吨数`、`待核单数` 和已办结/办理中批次。
- 办结/撤回：`POST /api/settlement/{id}/actions`，动作 `确认核销`（办结，回传核销吨数）
  或 `撤回记录`（释放占用的交接单重量）。结算申请同样可由通用资源接口登记。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，负责各模块的业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`
  （签收/交接等重动作额外返回确认吨数）。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

