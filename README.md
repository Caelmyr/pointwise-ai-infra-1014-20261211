# 轨检整数向量盒

## 本机运行

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m railvec demo
PYTHONPATH=src python3 -m railvec bench --records 1200
PYTHONPATH=src python3 -m railvec fuzz --attempts 10
```

## 工作流

```sh
export PYTHONPATH=src
python3 -m railvec train --label may --output /tmp/may-rail.json fixtures/may-01.csv fixtures/may-02.csv
python3 -m railvec install /tmp/may-rail.json
python3 -m railvec nearest main 0 0 0 --request track-3
python3 -m railvec history track-3
python3 -m railvec serve
```

训练台上的 `exact` 用于核验原始数据，轨旁设备 `nearest` 从活动目录查询。`compare` 比较两个目录的检索差别，`rollback` 恢复指定目录代。HTTP `GET /routes` 列列可用查询路由。

`split` 可按给定宽度重打包原始 CSV，`center` 对照计算精度，`slots` 查看整数格重叠，`batch fixtures/work-queries.json` 从同一代目录执行一批检索。

## 可选部署

`docker compose up --build` 启动只读查询服务。
