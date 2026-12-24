`timescale 1ns/1ps
module tb_service;
 reg clk=0,rx=1, response=1;
 wire tx, drive;
 reg [1:0] probes=1; wire power_en,wake_n;
 always #5 clk=~clk;
 top #(.DIV(12)) dut(.clk(clk),.rx(rx),.tx(tx),.probe(probes),.drive(drive),.power_en(power_en),.wake_n(wake_n));
 defparam dut.guard.MS=50;
 reg enable=0;
 always @(negedge clk) if (!enable && drive!==1'bz) $fatal(1,"unsafe output");
 task tick(input integer n); repeat(n) @(negedge clk); endtask
 task byte_in(input [7:0] b);
 integer i;
 begin rx=0;tick(12);for(i=0;i<8;i=i+1) begin rx=b[i]; tick(12); end rx=1;tick(12); end
 endtask
 task request(input [7:0] op,input [7:0] arg,input [7:0] len,input [15:0] word,input corrupt);
 reg [7:0] c;
 begin
   byte_in(165);byte_in(90);byte_in(op);byte_in(arg);byte_in(len);
   c=dut.crc(dut.crc(dut.crc(0,op),arg),len);
   if(len==2) begin byte_in(word[15:8]);byte_in(word[7:0]);c=dut.crc(dut.crc(c,word[15:8]),word[7:0]);end
   byte_in(c^corrupt);
 end endtask
 task finish_reply(input [7:0] expected);
 begin wait(dut.state==11); if(dut.err!==expected) $fatal(1,"status %h expected %h",dut.err,expected);
   wait(dut.state==0); tick(150);
 end endtask
 task control(input [7:0] op,input [7:0] expected);
 begin request(op,~op,0,0,0); finish_reply(expected); end endtask
 always @(negedge clk) begin
    if (wake_n===1'b1) $fatal(1,"wake must not source");
    if (!probes[1] && (drive!==1'bz || wake_n!==1'bz)) $fatal(1,"backfeed");
 end
 initial begin #4000000;$fatal(1,"timeout");end
 initial begin
   tick(100);
   if(power_en!==0 || wake_n!==1'bz) $fatal(1,"unsafe default");
   control('h51,'h19);
   tick(15500);
   request('h51,'hae,0,0,1);finish_reply(1);
   request('h51,0,0,0,0);finish_reply('h19);
   if(power_en!==0) $fatal(1,"enable via corrupted frame");
   request(65,12,2,16'h015a,0);finish_reply('h19);
   control('h51,0);
   if(!power_en) $fatal(1,"enable");
   control('h53,'h19);
   probes[1]=1;tick(600);
   control('h53,0);
   if(wake_n!==0) $fatal(1,"no wake");
   control('h52,'h19);
   tick(8000);
   if(wake_n!==1'bz) $fatal(1,"stuck wake");
   request(65,12,2,16'h015a,0);finish_reply('h19);
   control('h54,0);
   control('h52,'h19);
   control('h53,'h19);
   enable=1;request(65,12,2,16'h015a,0);wait(drive===0);
   tick(30);probes[1]=0;tick(6);probes[1]=1;
   finish_reply('h19);enable=0;
   if(!dut.guard.lost || !power_en) $fatal(1,"brownout latch");
   control('h55,0);
   control('h52,0);
   if(power_en!==0) $fatal(1,"no off");
   control('h51,'h19);
   probes[1]=0;tick(16000);
   control('h51,0);
   $display("PASS: CRC, default off, rail interlock, wake pulse, lock, brownout, discharge, restart");
   $finish;
 end
endmodule
