`timescale 1ns/1ps
module tb;
 reg clk=0,rx=1, response=1;
 wire tx, drive;
 reg [3:0] probes=0;
 always #5 clk=~clk;
 top #(.DIV(12)) dut(.clk(clk),.rx(rx),.tx(tx),.probe(probes),.drive(drive));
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
 integer i; reg [7:0] answer=8'ha6;
 initial begin #4000000;$fatal(1,"timeout");end
 initial begin
   tick(40);
   request(65,12,2,16'h015a,1);finish_reply(1);
   request(65,0,2,16'h015a,0);finish_reply(2);
   request(64,12,2,16'h015a,0);finish_reply(0);
   if(dut.used!==21) $fatal(1,"edge count %d",dut.used);
   request(66,12,2,16'h020b,0);finish_reply(0);
   if (dut.count!=11 || dut.results[10]!==10) $fatal(1,"simulated slave");
   request(16,15,0,0,0);finish_reply(0);
   probes=5;tick(9);probes=12;tick(9);
   request(18,0,0,0,0);finish_reply(0);
   if(dut.used!==3 || dut.trace[1][3:0]!==5 || dut.trace[2][3:0]!==12 ||
       dut.trace[2][31:4]-dut.trace[1][31:4]!=9) $fatal(1,"capture");
   enable=1;probes=1;
   request(65,12,2,16'h0201,0);
   wait(drive===0);tick(60);
   for(i=7;i>=0;i=i-1) begin
      probes=0;tick(answer[i]?48:12);probes=1;tick(answer[i]?12:48);
   end
   probes=0;tick(12);probes=1;
   finish_reply(0);
   if(dut.results[0]!==answer) $fatal(1,"decode");
   request(65,12,2,16'h0201,0);finish_reply(8'h14);
   enable=0; tick(10);
   $display("PASS: CRC, bounds, high-Z, virtual waveform, 4-channel capture, slave byte, timeout and release");
   $finish;
 end
endmodule
