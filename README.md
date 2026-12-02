# 婚庆策划执行平台

策划师、新人、供应商三方协作完成婚礼方案的提案设计、预算审核、流程编排和现场执行调度，确保每个环节按时落地。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 婚礼方案 | `proposal` | 方案书 | 婚礼主题、场地类型、宾客规模 |
| 场地面审 | `venue` | 场地记录 | 场地名称、可用档期、容纳人数 |
| 供应商报价 | `vendor_quote` | 报价单 | 供应商名称、服务品类、单价明细 |
| 流程彩排 | `runway` | 彩排记录 | 彩排日期、参与人员、环节时长 |
| 费用管控 | `cost_control` | 支出记录 | 费用项目、预算额度、实际支出 |
| 宾客名册 | `guest_list` | 宾客信息 | 宾客姓名、关系分类、席位安排 |
| 仪式流程 | `ceremony_flow` | 流程环节 | 环节名称、预定时间、负责人选 |
| 餐饮桌次 | `catering` | 宴席方案 | 菜单套餐、桌数安排、忌口清单 |
| 布置工程 | `decoration` | 布置方案 | 设计效果、材料清单、搭建日期 |
| 礼服试穿 | `dress_fitting` | 试穿记录 | 礼服款式、尺码修改、试穿日期 |
| 妆发造型 | `makeup` | 造型方案 | 化妆师、发型设计、试妆日期 |
| 摄影录像 | `photo_video` | 拍摄计划 | 摄影师、拍摄清单、取景地点 |
| 演出节目 | `entertainment` | 节目单 | 节目类型、表演时长、演员名单 |
| 婚车调度 | `transport` | 车辆安排 | 车辆型号、司机安排、接送路线 |
| 应急预案 | `emergency` | 应急方案 | 风险场景、备选方案、联系人 |
| 雨天防护物资 | `rain_material` | 防护物资 | 物资编号、规格尺寸、可承受雨量、物资/库存状态 |
| 预案物资领用单 | `material_requisition` | 领用单 | 需求明细、出库明细、待补明细、缺少配件 |
| 排期统筹 | `rehearsal_schedule` | 时间节点 | 任务名称、开始时间、截止时间 |
| 合同管理 | `contract` | 服务合同 | 签约方、服务内容、合同金额 |
| 善后收尾 | `post_wedding` | 收尾记录 | 归还事项、结算金额、完成日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 雨天防护物资可兑现领用

应急预案没有按「能承受的雨量 + 可立即领用状态」找物资的入口，新增专用页面 `/rain-supply`
（应急预案工作台内也有同名入口链接），由布置工程据预案物资领用确认实际出库的防雨布和固定件。

- 检索规则：尺寸/规格、可承受雨量、配件数量同时满足才算现成可交；残损、验收无效、仓库在途
  或仍被其他组实际占用的部件不计入；同一件物资只允许一个有效领用安排，接待与布置同一时段各办理
  也不能同时占用。
- 可兑现领用单：`GET /api/emergency/requisitions/fulfillable` 按队伍标注「可全额兑现 / 可部分领用 /
  暂不可交」、可立即出库清单与缺口。
- 布置工程办理接口（前缀 `/api/decoration/requisitions`）：
  - `POST /{id}/issue` 全额领用确认，库存不足时自动转部分领用并登记待补；
  - `POST /{id}/partial` 部分领用（如入口队先领一枚固定件，其余待补）；
  - `POST /{id}/damage` 备件损坏补报，已借出记录保留可回查，未到手的组合释放后可重新办理；
  - `POST /{id}/reject` 验收无效固定件隔离，不能再发，缺少配件回写同一记录；
  - `POST /{id}/receive` 仓库晚些送达同规格部件，验收入库后续办待补领用单。
- 物资检索入口：`GET /api/emergency/rain-materials/search`（按名称、雨量、规格、仅看可立即领用），
  库存汇总：`GET /api/emergency/rain-materials/summary`。
- 场景回归：`backend/tests/test_rain_supply.py` 覆盖「舞台优先 / 入口优先」两条决策路径与全部占用规则。
