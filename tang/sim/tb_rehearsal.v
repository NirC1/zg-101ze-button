`timescale 1ns/1ps
module tb_rehearsal;
 reg clk=0,rx=1, response=1;
 wire tx, drive;
 reg [3:0] probes=0;
 always #5 clk=~clk;
 top #(.DIV(12),.REHEARSAL(1)) dut(.clk(clk),.rx(rx),.tx(tx),.probe(probes),.drive(drive));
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
 initial begin #24000000;$fatal(1,"timeout");end
 initial begin
   tick(40);

   request(65,27,2,16'h015a,0);finish_reply(3);
   request(68,27,2,16'h015a,1);finish_reply(1);
   request(68,27,2,16'h015a,0);finish_reply(0);
   if (dut.results[0]!==1 || dut.results[1]!==8'h5a || dut.length!=2) $fatal(1,"start");
   for (i=0;i<256;i=i+1) begin
     request(68,6,2,{7'b0,i[0],i[7:0]},0);finish_reply(0);
     if (dut.results[0]!==i[0] || dut.results[1]!==i[7:0]) $fatal(1,"bad echo");
   end
   $display("PASS: isolated SWire pulse decode, 256 values, real-drive rejection, CRC");
   $finish;
 end
endmodule
