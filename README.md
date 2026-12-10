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

训练台的 `exact` 用于核验原始数据，轨旁设备 `nearest` 从活动目录查询。`compare` 比较两个目录的检索差别，`rollback` 恢复指定目录代。HTTP `GET /routes` 列列可用查询路由。

`split` 可按给定宽度重打包原始 CSV，`center` 对照计算精度，`slots` 查看整数格重叠，`batch fixtures/work-queries.json` 从同一代目录执行一批检索。

## 残差舱与精度模式

一个目录最多带一个残差舱，只覆盖一个分区的全部原型；其余分区继续走整数查询。`train` 默认按
`--bay auto` 分配：在需要小数存储的分区里依次比较整数格碰撞数、小数原型数、训练支持数，最后以
分区名降序判定，取第一名。`--sector <name>` 可显式指定（该分区必须确实需要小数存储），
`--bay none` 关闭残差舱。`train` 输出里的 `allocation` 会给出排序、入选分区与被推迟的分区。
残差舱只存该分区的分子/分母，不保存其他分区的精确坐标。

```sh
python3 -m railvec nearest yard 0 0 0                    # auto：有残差舱就精确比较
python3 -m railvec nearest yard 0 0 0 --precision integer-grid   # 兼容整数查询
python3 -m railvec nearest main 0 0 0 --precision residual-bay   # 出错：main 没有舱
```

`mode` 报告实际使用的表示：`residual-bay`（分数坐标、精确距离、原型名决定等距）或 `integer-grid`。

## 复查凭据

带 `--request` 的查询会返回 `review_credential`，持久化目录代、目录指纹、校准代、分区、精度模式以及
当时的候选顺序。换版后可用 `review-credential` 在原目录上复核，不会切换活动目录，也不影响复跑时
新发起的查询：

```sh
python3 -m railvec nearest main 0 0 0 --request ticket-9
python3 -m railvec credentials --request ticket-9
python3 -m railvec review-credential 1
python3 -m railvec review ticket-9      # 用当下的活动目录重新查询
```

## 可选部署

`docker compose up --build` 启动只读查询服务。
