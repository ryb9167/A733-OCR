# Android Build

```
mm
```

find in ~/out/target/product/xxx/vendor/bin/chineseocr

Burn firmare，then will be found in device /vendor/bin/chineseocr.



#  Run Demo


1. push chineseocr into device /data or sdcard dir

2. push model and input_data info device

3. run command `./chineseocr -d model -1 dbnet_1024 -2 angle_net -3 crnn_lite_lstm_256 -4 keys.txt -i input_data/1.jpg`, print result as,

```
FullDetectTime(715.167458ms)
我们在全志科技
AI
芯片
起飞12345666666 !
```

4. view 1.jpg-result.jpg in device path

